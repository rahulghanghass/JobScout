//! Full-board collection for Workday, Oracle Recruiting Cloud and classic iCIMS.
//! Reads the public JSON or HTML that each portal's own search page loads, after
//! checking robots.txt. A scan that cannot prove it is complete is an error.
use super::*;
use scraper::{ElementRef, Html, Selector};

/// shortcut: at most this many descriptions per employer and run; the rest follow on later runs.
const MAX_DETAILS: usize = 200;
const MAX_LISTED: u64 = 10_000;
/// Workday stops counting here, so a board at the cap cannot be proven complete.
const WORKDAY_CAP: u64 = 2_000;

pub fn supported(e: &Employer) -> bool {
    match e.platform.as_str() {
        "Workday" | "Oracle Recruiting Cloud" => true,
        "iCIMS" => host(&e.board).is_some_and(|h| h.ends_with(".icims.com")),
        _ => false,
    }
}
fn host(url: &str) -> Option<String> {
    Url::parse(url).ok()?.host_str().map(str::to_owned)
}

// ---------------------------------------------------------------- robots.txt

#[derive(Default)]
struct Robots {
    rules: Vec<(bool, String)>,
    delay: f64,
}
impl Robots {
    fn parse(text: &str) -> Self {
        let (mut ours, mut any) = (None::<Self>, Self::default());
        let (mut agents, mut in_rules) = (Vec::<String>::new(), false);
        for line in text.trim_start_matches('\u{feff}').lines() {
            let line = line.split('#').next().unwrap_or("");
            let Some((k, v)) = line.split_once(':') else {
                continue;
            };
            let (k, v) = (k.trim().to_lowercase(), v.trim());
            if k == "user-agent" {
                if in_rules {
                    agents.clear();
                    in_rules = false;
                }
                agents.push(v.to_lowercase());
                continue;
            }
            if !["allow", "disallow", "crawl-delay"].contains(&k.as_str()) {
                continue;
            }
            in_rules = true;
            let add = |r: &mut Self| match k.as_str() {
                "crawl-delay" => r.delay = r.delay.max(v.parse().unwrap_or(0.0)),
                _ if !v.is_empty() => r.rules.push((k == "allow", v.to_owned())),
                _ => {}
            };
            if agents.iter().any(|a| a == "pilotjobscout") {
                add(ours.get_or_insert_with(Self::default));
            }
            if agents.iter().any(|a| a == "*") {
                add(&mut any);
            }
        }
        ours.unwrap_or(any)
    }
    /// Longest matching rule wins and Allow wins a tie (RFC 9309).
    fn allows(&self, url: &Url) -> bool {
        let path = match url.query() {
            Some(q) => format!("{}?{q}", url.path()),
            None => url.path().to_owned(),
        };
        self.rules
            .iter()
            .filter(|(_, p)| rule_matches(p, &path))
            .max_by_key(|(allow, p)| (p.len(), *allow))
            .is_none_or(|(allow, _)| *allow)
    }
}
fn rule_matches(pattern: &str, path: &str) -> bool {
    let anchored = pattern.ends_with('$');
    let mut parts = pattern.trim_end_matches('$').split('*');
    let Some(mut rest) = path.strip_prefix(parts.next().unwrap_or("")) else {
        return false;
    };
    let parts: Vec<&str> = parts.collect();
    for (n, p) in parts.iter().enumerate() {
        if anchored && n + 1 == parts.len() {
            return rest.ends_with(p);
        }
        match rest.find(p) {
            Some(i) => rest = &rest[i + p.len()..],
            None => return false,
        }
    }
    !anchored || rest.is_empty()
}

// ---------------------------------------------------------------- polite session

struct Session<'a, T> {
    t: &'a T,
    e: &'a Employer,
    gate: &'a DefaultDirectRateLimiter,
    policy: RetryPolicy,
    robots: Robots,
}
impl<'a, T: Transport> Session<'a, T> {
    async fn open(
        t: &'a T,
        e: &'a Employer,
        gate: &'a DefaultDirectRateLimiter,
        policy: RetryPolicy,
    ) -> Result<Self> {
        let url = Url::parse(&e.board)?.join("/robots.txt")?;
        let r = request(t, e, url.as_str(), None, gate, policy).await?;
        let robots = match r.status {
            404 | 410 => Robots::default(),
            200 => Robots::parse(&String::from_utf8_lossy(&r.body)),
            n => bail!("employer {}: robots.txt HTTP {n}, not collected", e.i),
        };
        let s = Self {
            t,
            e,
            gate,
            policy,
            robots,
        };
        ensure!(
            s.robots.allows(&Url::parse(&e.board)?),
            "employer {}: board disallowed by robots.txt",
            e.i
        );
        Ok(s)
    }
    async fn fetch(&self, url: &str, body: Option<&Value>) -> Result<Response> {
        let u = Url::parse(url)?;
        ensure!(
            u.scheme() == "https"
                && Some(u.host_str().unwrap_or("")) == host(&self.e.board).as_deref(),
            "employer {}: refused off-board URL {url}",
            self.e.i
        );
        ensure!(
            self.robots.allows(&u),
            "employer {}: disallowed by robots.txt: {url}",
            self.e.i
        );
        if self.robots.delay > self.e.seconds as f64 {
            sleep(Duration::from_secs_f64(self.robots.delay.min(600.0))).await;
        }
        request(self.t, self.e, url, body, self.gate, self.policy).await
    }
    async fn json(&self, url: &str, body: Option<&Value>) -> Result<Value> {
        let r = expect_ok(self.fetch(url, body).await?, self.e)?;
        serde_json::from_slice(&r.body)
            .with_context(|| format!("employer {}: response is not valid JSON", self.e.i))
    }
}

// ---------------------------------------------------------------- listing

#[derive(Default)]
struct Listing {
    jobs: Vec<Job>,
    seen: HashSet<String>,
    pages: u64,
    total: Option<u64>,
}
impl Listing {
    /// An empty or overlapping page means this is not one clean snapshot of the board.
    fn add(&mut self, page: Vec<Job>) -> Result<()> {
        self.pages += 1;
        ensure!(
            !page.is_empty(),
            "partial board: page {} is empty after {} postings",
            self.pages,
            self.jobs.len()
        );
        for j in page {
            ensure!(
                self.seen.insert(j.posting_id.clone()),
                "partial board: posting {} repeated on page {}",
                j.posting_id,
                self.pages
            );
            self.jobs.push(j);
        }
        Ok(())
    }
    fn finish(self) -> Result<Self> {
        if let Some(n) = self.total {
            ensure!(
                n == self.jobs.len() as u64,
                "partial board: {} of {n} postings",
                self.jobs.len()
            );
        }
        Ok(self)
    }
}
fn last_segment(url: &str) -> Result<String> {
    let u = Url::parse(url)?;
    let s = u.path_segments().and_then(|mut p| p.next_back());
    Ok(s.filter(|s| !s.is_empty())
        .context("board path")?
        .to_owned())
}
/// Site code and origin for `.../sites/{site}/jobs`.
fn oracle_site(board: &str) -> Result<(String, String)> {
    let (base, rest) = board.split_once("/sites/").context("Oracle site")?;
    let site = rest.split('/').next().context("Oracle site")?;
    Ok((format!("{base}/sites/{site}"), site.to_owned()))
}
/// `(API base, public base)` for a Workday career site.
fn workday_bases(board: &str) -> Result<(String, String)> {
    let (h, site) = (host(board).context("host")?, last_segment(board)?);
    let tenant = h.split('.').next().unwrap_or("");
    Ok((
        format!("https://{h}/wday/cxs/{tenant}/{site}"),
        format!("https://{h}/{site}"),
    ))
}

async fn list<T: Transport>(s: &Session<'_, T>) -> Result<Listing> {
    let mut all = Listing::default();
    match s.e.platform.as_str() {
        "Workday" => {
            let (api, public) = workday_bases(&s.e.board)?;
            loop {
                let body =
                    json!({"appliedFacets":{},"limit":20,"offset":all.jobs.len(),"searchText":""});
                let v = s.json(&format!("{api}/jobs"), Some(&body)).await?;
                // Only the first page carries the real total; later pages report 0.
                let total = *all
                    .total
                    .get_or_insert(v["total"].as_u64().context("total")?);
                ensure!(
                    total < WORKDAY_CAP,
                    "partial board: Workday count cap reached"
                );
                all.add(workday_page(&v, &public)?)?;
                if all.jobs.len() as u64 >= total {
                    break;
                }
            }
        }
        "Oracle Recruiting Cloud" => {
            let (public, site) = oracle_site(&s.e.board)?;
            let origin = format!("https://{}", host(&s.e.board).context("host")?);
            loop {
                let v = s.json(&format!(
                    "{origin}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations&finder=findReqs;siteNumber={site},limit=100,offset={},sortBy=POSTING_DATES_DESC",
                    all.jobs.len()
                ), None).await?;
                let v = &v["items"][0];
                let total = v["TotalJobsCount"].as_u64().context("TotalJobsCount")?;
                ensure!(
                    *all.total.get_or_insert(total) == total && total <= MAX_LISTED,
                    "partial board: total changed or above {MAX_LISTED}"
                );
                all.add(oracle_page(v, &public)?)?;
                if all.jobs.len() as u64 >= total {
                    break;
                }
            }
        }
        _ => {
            all.total = icims_total(s).await?;
            loop {
                let mut u = Url::parse(&s.e.board)?;
                u.query_pairs_mut()
                    .append_pair("in_iframe", "1")
                    .append_pair("pr", &all.pages.to_string());
                let r = expect_ok(s.fetch(u.as_str(), None).await?, s.e)?;
                let (page, of, jobs) = icims_page(&String::from_utf8_lossy(&r.body), &s.e.board)?;
                ensure!(
                    page == all.pages + 1 && of <= 500,
                    "partial board: iCIMS page {page} of {of}"
                );
                all.add(jobs)?;
                if page == of {
                    break;
                }
            }
        }
    }
    all.finish()
}
/// iCIMS pages state no job count. The sitemap named in robots.txt gives an independent one.
async fn icims_total<T: Transport>(s: &Session<'_, T>) -> Result<Option<u64>> {
    let url = Url::parse(&s.e.board)?.join("/sitemap.xml")?;
    let r = s.fetch(url.as_str(), None).await?;
    if [404, 410].contains(&r.status) {
        return Ok(None);
    }
    let body = String::from_utf8_lossy(&expect_ok(r, s.e)?.body).into_owned();
    let ids: HashSet<&str> = body
        .split("/jobs/")
        .skip(1)
        .filter_map(|x| x.split_once('/'))
        .map(|(id, _)| id)
        .filter(|id| !id.is_empty() && id.bytes().all(|b| b.is_ascii_digit()))
        .collect();
    Ok(Some(ids.len() as u64))
}
fn workday_page(v: &Value, public: &str) -> Result<Vec<Job>> {
    let items = v["jobPostings"].as_array().context("jobPostings")?;
    items
        .iter()
        .map(|j| {
            let path = j["externalPath"].as_str().context("externalPath")?;
            ensure!(path.starts_with("/job/"), "unexpected Workday path");
            Ok(Job {
                // The suffix stays fixed when a title edit changes the rest of the path.
                posting_id: path.rsplit(['_', '/']).next().unwrap_or("").to_owned(),
                title: val(&j["title"]),
                detail: format!("{public}{path}"),
                ..Job::default()
            })
        })
        .collect()
}
fn oracle_us(j: &Value) -> bool {
    let other = j["secondaryLocations"].as_array().into_iter().flatten();
    j["PrimaryLocationCountry"] == "US" || other.into_iter().any(|l| l["CountryCode"] == "US")
}
fn oracle_page(v: &Value, public: &str) -> Result<Vec<Job>> {
    let items = v["requisitionList"].as_array().context("requisitionList")?;
    items
        .iter()
        .map(|j| {
            let id = j["Id"].as_str().context("Id")?;
            ensure!(
                id.chars()
                    .all(|c| c.is_ascii_alphanumeric() || "-_".contains(c)),
                "unexpected Oracle Id"
            );
            Ok(Job {
                posting_id: id.to_owned(),
                title: val(&j["Title"]),
                location: opt(&j["PrimaryLocation"]),
                explicit_us: Some(oracle_us(j)),
                requisition: Some(id.to_owned()),
                detail: format!("{public}/job/{id}"),
                work_arrangement: opt(&j["WorkplaceType"]),
                ..Job::default()
            })
        })
        .collect()
}
fn css(s: &str) -> Selector {
    Selector::parse(s).expect("static selector")
}
fn text(e: ElementRef) -> String {
    let s: String = e.text().collect();
    s.split_whitespace().collect::<Vec<_>>().join(" ")
}
/// Returns `(page number, page count, postings)`.
fn icims_page(html: &str, board: &str) -> Result<(u64, u64, Vec<Job>)> {
    let doc = Html::parse_document(html);
    let words = doc
        .select(&css(".iCIMS_SubHeader_Jobs"))
        .map(text)
        .find(|t| t.contains("Page "))
        .context("iCIMS page marker missing")?;
    let mut n = words
        .split("Page ")
        .nth(1)
        .unwrap_or("")
        .split(" of ")
        .map(|x| x.trim().parse::<u64>().context("iCIMS page marker"));
    let (page, of) = (n.next().context("page")??, n.next().context("pages")??);
    let base = Url::parse(board)?;
    let mut jobs = Vec::<Job>::new();
    for a in doc.select(&css(".iCIMS_JobsTable .title a[href]")) {
        let mut u = base.join(a.value().attr("href").unwrap_or(""))?;
        u.set_query(None);
        let seg: Vec<&str> = u.path().split('/').collect();
        let ["", "jobs", id, _, "job"] = seg[..] else {
            bail!("unexpected iCIMS job link {u}")
        };
        ensure!(u.host_str() == base.host_str(), "off-board iCIMS link {u}");
        let h3 = a.select(&css("h3")).next().context("iCIMS title")?;
        jobs.push(Job {
            posting_id: id.to_owned(),
            title: text(h3),
            detail: u.to_string(),
            ..Job::default()
        });
    }
    Ok((page, of, jobs))
}

// ---------------------------------------------------------------- details

/// Fill in the description and location fields. Source dates stay labels: none of
/// these portals documents its date as the first publication time.
async fn detail<T: Transport>(s: &Session<'_, T>, j: &mut Job) -> Result<()> {
    match s.e.platform.as_str() {
        "Workday" => {
            let (api, public) = workday_bases(&s.e.board)?;
            let path = j.detail.strip_prefix(&public).context("Workday path")?;
            let v = s.json(&format!("{api}{path}"), None).await?;
            workday_detail(&v["jobPostingInfo"], j)
        }
        "Oracle Recruiting Cloud" => {
            let (_, site) = oracle_site(&s.e.board)?;
            let v = s.json(&format!(
                "https://{}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?expand=all&onlyData=true&finder=ById;Id=%22{}%22,siteNumber={site}",
                host(&s.e.board).context("host")?, j.posting_id
            ), None).await?;
            oracle_detail(&v["items"][0], j)
        }
        _ => {
            let r = expect_ok(
                s.fetch(&format!("{}?in_iframe=1", j.detail), None).await?,
                s.e,
            )?;
            icims_detail(&String::from_utf8_lossy(&r.body), j)
        }
    }
}
fn workday_detail(v: &Value, j: &mut Job) -> Result<()> {
    j.description = Some(
        v["jobDescription"]
            .as_str()
            .context("jobDescription")?
            .to_owned(),
    );
    let mut places = vec![val(&v["location"])];
    places.extend(
        v["additionalLocations"]
            .as_array()
            .into_iter()
            .flatten()
            .map(val),
    );
    j.location = Some(places.join("; "));
    // shortcut: only the primary country is structured; a foreign job with a US second site stays out.
    j.explicit_us = Some(v["country"]["descriptor"] == "United States of America");
    j.requisition = opt(&v["jobReqId"]);
    j.employment_type = opt(&v["timeType"]);
    j.work_arrangement = opt(&v["remoteType"]);
    j.date_label = opt(&v["startDate"]).map(|d| format!("Workday startDate {d}"));
    Ok(())
}
fn oracle_detail(v: &Value, j: &mut Job) -> Result<()> {
    let mut parts = vec![v["ExternalDescriptionStr"]
        .as_str()
        .context("ExternalDescriptionStr")?
        .to_owned()];
    for (name, key) in [
        ("Responsibilities", "ExternalResponsibilitiesStr"),
        ("Qualifications", "ExternalQualificationsStr"),
        ("About the employer", "CorporateDescriptionStr"),
    ] {
        let body = val(&v[key]);
        if !Html::parse_fragment(&body)
            .root_element()
            .text()
            .all(|t| t.trim().is_empty())
        {
            parts.push(format!("<h3>{name}</h3>\n{body}"));
        }
    }
    j.description = Some(parts.join("\n"));
    j.employment_type = opt(&v["JobSchedule"]);
    j.date_label =
        opt(&v["ExternalPostedStartDate"]).map(|d| format!("Oracle ExternalPostedStartDate {d}"));
    Ok(())
}
fn icims_detail(html: &str, j: &mut Job) -> Result<()> {
    let doc = Html::parse_document(html);
    let v = doc
        .select(&css(r#"script[type="application/ld+json"]"#))
        .filter_map(|s| serde_json::from_str::<Value>(&s.text().collect::<String>()).ok())
        .find(|v| v["@type"] == "JobPosting")
        .context("no JobPosting data")?;
    j.description = Some(v["description"].as_str().context("description")?.to_owned());
    let places: Vec<&Value> = v["jobLocation"]
        .as_array()
        .into_iter()
        .flatten()
        .map(|l| &l["address"])
        .collect();
    j.explicit_us = Some(places.iter().any(|a| a["addressCountry"] == "US"));
    let name = |a: &&Value| {
        ["addressLocality", "addressRegion", "addressCountry"]
            .map(|k| val(&a[k]))
            .into_iter()
            .filter(|x| !x.is_empty() && x != "UNAVAILABLE")
            .collect::<Vec<_>>()
            .join(", ")
    };
    j.location = Some(places.iter().map(name).collect::<Vec<_>>().join("; "));
    j.employment_type = opt(&v["employmentType"]);
    j.date_label = opt(&v["datePosted"]).map(|d| format!("iCIMS datePosted {d}"));
    let (dt, dd) = (css("dt"), css("dd"));
    j.requisition = doc
        .select(&css(".iCIMS_JobHeaderTag"))
        .find(|t| {
            t.select(&dt)
                .any(|x| text(x).eq_ignore_ascii_case("requisition id"))
        })
        .and_then(|t| t.select(&dd).next().map(text));
    j.apply = doc
        .select(&css(r#"a[href*="mode=apply"]"#))
        .next()
        .map(|_| format!("{}?mode=apply&apply=yes", j.detail));
    Ok(())
}

/// shortcut: an edited description is noticed only when its weekly turn comes round.
fn weekly_turn(id: &str, day: i64) -> bool {
    id.bytes().map(i64::from).sum::<i64>() % 7 == day % 7
}

/// Scan the whole board, then read descriptions that are not stored yet.
/// Fields left null mean "not read in this run" and keep their stored value.
pub async fn collect<T: Transport>(
    t: &T,
    e: &Employer,
    gate: &DefaultDirectRateLimiter,
    policy: RetryPolicy,
    known: &HashSet<(i64, String)>,
) -> Result<Value> {
    let s = Session::open(t, e, gate, policy).await?;
    let mut all = list(&s)
        .await
        .with_context(|| format!("employer {}: board scan", e.i))?;
    let day = chrono::Utc::now().timestamp() / 86_400;
    let stored = |j: &Job| known.contains(&(e.i, j.posting_id.clone()));
    let mut todo: Vec<&mut Job> = all
        .jobs
        .iter_mut()
        .filter(|j| !stored(j) || weekly_turn(&j.posting_id, day))
        .collect();
    todo.sort_by_key(|j| stored(j));
    // A board whose employer match is unresolved never reaches active_us; skip its descriptions.
    todo.truncate(if e.review.is_empty() { MAX_DETAILS } else { 0 });
    let wanted = todo.len();
    let mut read = 0;
    for j in todo {
        match detail(&s, j).await {
            Ok(()) => read += 1,
            Err(x) => {
                warn!(i = e.i, id = j.posting_id, error = %format!("{x:#}"), "no description");
                // Closed mid-scan or unreadable: skip it. A refusal may be a limit: stop asking.
                if x.downcast_ref::<Refused>()
                    .is_some_and(|r| ![404, 410].contains(&r.status))
                {
                    break;
                }
            }
        }
    }
    info!(
        i = e.i,
        listed = all.jobs.len(),
        pages = all.pages,
        read,
        wanted,
        "board"
    );
    Ok(
        json!({"i":e.i,"time":chrono::Utc::now().to_rfc3339(),"jobs":all.jobs,
        "board":{"declared_total":all.total,"pages":all.pages}}),
    )
}

#[cfg(test)]
mod tests {
    use super::super::tests::{employer, ok, status, Mock, FAST};
    use super::*;
    use std::sync::atomic::Ordering;

    fn html(body: &str) -> Result<Response, TransportError> {
        Ok(Response {
            status: 200,
            body: body.as_bytes().to_vec(),
            ..Response::default()
        })
    }
    fn workday(ids: std::ops::Range<usize>, total: usize) -> Result<Response, TransportError> {
        let jobs: Vec<Value> = ids
            .map(|n| json!({"title":format!("T{n}"),"externalPath":format!("/job/Site/T_{n}-1")}))
            .collect();
        ok(&json!({"total":total,"jobPostings":jobs}))
    }
    fn workday_body(text: &str) -> Result<Response, TransportError> {
        ok(
            &json!({"jobPostingInfo":{"jobDescription":text,"location":"Williamsburg","jobReqId":"JR1",
            "country":{"descriptor":"United States of America"},"startDate":"2026-12-11",
            "timeType":"Full time","remoteType":"Hybrid"}}),
        )
    }
    async fn run(
        i: i64,
        script: Vec<Result<Response, TransportError>>,
        known: &[&str],
    ) -> (Result<Value>, usize) {
        let m = Mock::new(script);
        let known = known.iter().map(|p| (i, p.to_string())).collect();
        let g = gate(Duration::from_millis(1));
        let r = collect(&m, &employer(i), &g, FAST, &known).await;
        (r, m.calls.load(Ordering::SeqCst))
    }
    fn msg(r: Result<Value>) -> String {
        format!("{:#}", r.unwrap_err())
    }

    #[test]
    fn robots_rules() {
        let allows = |txt: &str, url: &str| Robots::parse(txt).allows(&Url::parse(url).unwrap());
        assert!(!allows(
            "User-Agent: *\nDisallow: /\n",
            "https://x.invalid/a"
        ));
        assert!(allows("", "https://x.invalid/a"));
        // Our own group replaces the wildcard group; a blank agent is not ours.
        let own = "User-agent: *\nDisallow: /\n\nUser-agent: PilotJobScout\nDisallow: /b\n";
        assert!(allows(own, "https://x.invalid/a"));
        assert!(!allows(own, "https://x.invalid/b?q=1"));
        assert!(allows("User-agent:\nDisallow: /\n", "https://x.invalid/a"));
        let icims = "User-agent: *\nDisallow: /jobs/*login\nAllow: /jobs/ok$\nDisallow: /jobs/ok";
        assert!(!allows(icims, "https://x.invalid/jobs/1/login"));
        assert!(allows(icims, "https://x.invalid/jobs/1/job"));
        assert!(allows(icims, "https://x.invalid/jobs/ok"));
        assert!(!allows(icims, "https://x.invalid/jobs/ok2"));
        assert_eq!(Robots::parse("User-agent: *\nCrawl-delay: 5").delay, 5.0);
    }
    #[tokio::test]
    async fn workday_reads_every_page_and_known_descriptions_are_skipped() {
        // Day-independent: every known ID is refreshed on one weekday, so use one that is not today.
        let day = chrono::Utc::now().timestamp() / 86_400;
        let known: Vec<String> = (0..45)
            .map(|n| format!("{n}-1"))
            .filter(|p| !weekly_turn(p, day) && p != "44-1")
            .collect();
        let unread = 45 - known.len();
        let mut script = vec![
            status(404, &[]),
            workday(0..20, 45),
            workday(20..40, 0),
            workday(40..45, 0),
        ];
        script.extend((0..unread).map(|_| workday_body("<p>Duties</p>")));
        let known: Vec<&str> = known.iter().map(String::as_str).collect();
        let (r, calls) = run(18, script, &known).await;
        let v = r.unwrap();
        assert_eq!(v["jobs"].as_array().unwrap().len(), 45);
        assert_eq!(v["board"], json!({"declared_total":45,"pages":3}));
        assert_eq!(calls, 4 + unread);
        let j = &v["jobs"][44];
        assert_eq!(j["description"], "<p>Duties</p>");
        assert_eq!(j["explicit_us"], true);
        assert_eq!(j["date_label"], "Workday startDate 2026-12-11");
        assert!(
            j["first_published"].is_null(),
            "a start date is not a clock"
        );
    }
    #[tokio::test]
    async fn incomplete_scans_are_errors() {
        let robots = || status(404, &[]);
        for (script, want) in [
            (
                vec![robots(), workday(0..20, 45), workday(0..0, 0)],
                "is empty",
            ),
            (
                vec![robots(), workday(0..20, 45), workday(19..39, 0)],
                "repeated",
            ),
            (vec![robots(), workday(0..20, 2000)], "cap"),
            (vec![robots(), workday(0..0, 0)], "is empty"),
            (vec![robots(), workday(0..20, 15)], "20 of 15"),
            (
                vec![robots(), workday(0..20, 45), status(429, &[])],
                "HTTP 429",
            ),
            (vec![robots(), ok(&json!({"jobPostings":[]}))], "total"),
            (vec![status(429, &[])], "robots.txt HTTP 429"),
            (
                vec![html("User-agent: *\nDisallow: /")],
                "disallowed by robots.txt",
            ),
        ] {
            let (r, _) = run(18, script, &[]).await;
            let m = msg(r);
            assert!(m.contains(want) && m.contains("employer 18"), "{m}");
        }
    }
    #[tokio::test]
    async fn a_refused_description_stops_reading_but_keeps_the_listing() {
        let (r, calls) = run(
            18,
            vec![
                status(404, &[]),
                workday(0..4, 4),
                status(404, &[]),         // closed mid-scan: skip
                ok(&json!({"odd":true})), // unreadable: skip
                status(403, &[]),         // refused: stop
                workday_body("never read"),
            ],
            &[],
        )
        .await;
        let v = r.unwrap();
        assert_eq!(calls, 5);
        assert_eq!(v["jobs"].as_array().unwrap().len(), 4);
        assert!(v["jobs"]
            .as_array()
            .unwrap()
            .iter()
            .all(|j| j["description"].is_null()));
    }
    #[tokio::test]
    async fn oracle_board_and_detail() {
        let item = |id: &str, c: &str| json!({"Id":id,"Title":"T","PrimaryLocation":"P","PrimaryLocationCountry":c,"secondaryLocations":[]});
        let list = ok(
            &json!({"items":[{"TotalJobsCount":2,"requisitionList":[item("2455","US"),item("7","IN")]}]}),
        );
        let detail = || {
            ok(
                &json!({"items":[{"ExternalDescriptionStr":"Duties","ExternalResponsibilitiesStr":"<br>",
            "ExternalQualificationsStr":"Degree","JobSchedule":"Full time","ExternalPostedStartDate":"2026-12-11T16:19:06+00:00"}]}),
            )
        };
        let (r, _) = run(8, vec![status(404, &[]), list, detail(), detail()], &[]).await;
        let v = r.unwrap();
        let (a, b) = (&v["jobs"][0], &v["jobs"][1]);
        assert_eq!(
            (&a["explicit_us"], &b["explicit_us"]),
            (&json!(true), &json!(false))
        );
        assert_eq!(a["description"], "Duties\n<h3>Qualifications</h3>\nDegree");
        assert!(a["first_published"].is_null());
        assert!(a["detail"]
            .as_str()
            .unwrap()
            .ends_with("/sites/CX_1/job/2455"));
        // A hostile identifier never reaches a URL.
        let bad =
            ok(&json!({"items":[{"TotalJobsCount":1,"requisitionList":[item("1,x=\"","US")]}]}));
        assert!(msg(run(8, vec![status(404, &[]), bad], &[]).await.0).contains("Oracle Id"));
        // Group boards under review are listed without reading descriptions.
        let list = ok(&json!({"items":[{"TotalJobsCount":1,"requisitionList":[item("9","US")]}]}));
        assert_eq!(run(68, vec![status(404, &[]), list], &[]).await.1, 2);
    }
    #[tokio::test]
    async fn icims_pages_and_detail() {
        let page = |n: u32, of: u32, id: u32| {
            html(&format!(
                r#"<h2 class="iCIMS_SubHeader_Jobs">Search Results
 Page {n} of {of}</h2><ul class="iCIMS_JobsTable"><li><div class="title">
<a href="https://careers-springswindowfashions.icims.com/jobs/{id}/a/job?in_iframe=1"><span>Title</span><h3> Product  Manager</h3></a></div></li></ul>"#
            ))
        };
        let sitemap = |ids: &[u32]| {
            let locs: String = ids
                .iter()
                .map(|n| format!("<loc>https://x.invalid/jobs/{n}/a/job</loc>"))
                .collect();
            html(&format!("<loc>https://x.invalid/jobs/intro</loc>{locs}"))
        };
        let detail = || {
            html(
                r#"<script type="application/ld+json">{"@type":"JobPosting","description":"<p>D</p>","datePosted":"2026-12-11T05:00:00.000Z","employmentType":"FULL_TIME","jobLocation":[{"address":{"addressCountry":"US","addressRegion":"WI","addressLocality":"MIDDLETON"}}]}</script>
<div class="iCIMS_JobHeaderTag"><dt>Requisition ID</dt><dd><span> 2026-1</span></dd></div><a href="/jobs/1/a/job?mode=apply&amp;apply=yes">Apply</a>"#,
            )
        };
        let script = vec![
            status(404, &[]),
            sitemap(&[1, 2]),
            page(1, 2, 1),
            page(2, 2, 2),
            detail(),
            detail(),
        ];
        let v = run(61, script, &[]).await.0.unwrap();
        let j = &v["jobs"][0];
        assert_eq!(v["jobs"].as_array().unwrap().len(), 2);
        assert_eq!(
            (&j["title"], &j["requisition"]),
            (&json!("Product Manager"), &json!("2026-1"))
        );
        assert_eq!(
            (&j["location"], &j["explicit_us"]),
            (&json!("MIDDLETON, WI, US"), &json!(true))
        );
        assert!(j["apply"]
            .as_str()
            .unwrap()
            .ends_with("/job?mode=apply&apply=yes"));
        assert!(
            j["first_published"].is_null(),
            "midnight datePosted is a date, not a clock"
        );
        // The site answering page 1 again must not pass as page 2.
        let gone = || status(404, &[]);
        let again = vec![gone(), gone(), page(1, 2, 1), page(1, 2, 1)];
        assert!(msg(run(61, again, &[]).await.0).contains("page 1 of 2"));
        // The pages agree with each other, but the sitemap knows one more job.
        let short = vec![gone(), sitemap(&[1, 2]), page(1, 1, 1)];
        assert!(msg(run(61, short, &[]).await.0).contains("1 of 2 postings"));
        let blocked = vec![gone(), gone(), html("<title>Verify you are human</title>")];
        assert!(msg(run(61, blocked, &[]).await.0).contains("marker missing"));
    }
}
