//! Full-board collection: robots.txt, completeness checks, budgets and the adapters for
//! Workday, Oracle Recruiting Cloud and classic iCIMS. Other portals are in `portals.rs`.
//! A scan that cannot prove it is complete is read again, then stored as a partial list when the
//! count is nearly right, and refused otherwise.
use super::*;
use scraper::{ElementRef, Html, Selector};

pub const MAX_LISTED: u64 = 10_000;
/// Some Workday sites stop counting here. Others report larger totals correctly.
const WORKDAY_CAP: u64 = 2_000;

pub fn supported(e: &Employer) -> bool {
    let listed = ["Workday", "Oracle Recruiting Cloud", "iCIMS"].contains(&e.platform.as_str());
    e.feed.is_empty()
        && (e.status == FULL && (listed || portals::known(&e.platform))
            || e.status == PARTIAL && portals::known(&e.platform))
}
pub fn host(url: &str) -> Option<String> {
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

pub struct Session<'a, T> {
    t: &'a T,
    pub e: &'a Employer,
    gate: &'a Gate,
    policy: RetryPolicy,
    robots: Robots,
}
impl<'a, T: Transport> Session<'a, T> {
    pub(super) async fn open(
        t: &'a T,
        e: &'a Employer,
        gate: &'a Gate,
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
    pub fn allows(&self, url: &str) -> bool {
        Url::parse(url).is_ok_and(|u| self.robots.allows(&u))
    }
    pub async fn fetch(&self, url: &str, body: Option<&Value>) -> Result<Response> {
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
    pub async fn json(&self, url: &str, body: Option<&Value>) -> Result<Value> {
        let r = expect_ok(self.fetch(url, body).await?, self.e)?;
        serde_json::from_slice(&r.body)
            .with_context(|| format!("employer {}: response is not valid JSON", self.e.i))
    }
}

// ---------------------------------------------------------------- listing

#[derive(Default)]
pub struct Listing {
    pub jobs: Vec<Job>,
    seen: HashSet<String>,
    /// The postings of each page in order. The same page twice means that the portal goes in circles.
    signatures: HashSet<Vec<String>>,
    /// Postings shown again on a later page, because the board moved during the scan.
    pub repeats: u64,
    pub pages: u64,
    pub total: Option<u64>,
    /// The portal shows fewer jobs than it states. Such a list proves no removal.
    pub partial: bool,
}
/// Within 5 percent. A larger gap is a failed scan and not a board that moved. history.py checks the same limit.
fn near(have: u64, want: u64) -> bool {
    have.abs_diff(want) * 20 <= want
}
impl Listing {
    pub fn add(&mut self, page: Vec<Job>) -> Result<()> {
        self.pages += 1;
        ensure!(
            !page.is_empty(),
            "partial board: page {} is empty after {} postings",
            self.pages,
            self.jobs.len()
        );
        ensure!(
            self.signatures.insert(page.iter().map(Job::key).collect()),
            "partial board: page {} repeated an earlier page",
            self.pages
        );
        for j in page {
            let mut key = j.key();
            // Two openings that look the same are two jobs when neither has a number or an address.
            while j.anonymous() && self.seen.contains(&key) {
                key.push('+');
            }
            if self.seen.insert(key) {
                self.jobs.push(j);
            } else {
                self.repeats += 1;
            }
        }
        Ok(())
    }
    /// Add one page of a search that began after `start` jobs, has shown `rows` postings and states `want`.
    /// False when the search has nothing more to show.
    fn take(&mut self, page: Vec<Job>, start: usize, rows: usize, want: u64) -> Result<bool> {
        let before = self.jobs.len();
        let have = (before - start) as u64;
        if page.is_empty() && have > 0 && near(have, want) {
            return Ok(false);
        }
        self.add(page)?;
        let grew = self.jobs.len() > before;
        Ok(((self.jobs.len() - start) as u64) < want && (grew || (rows as u64) < want))
    }
    /// Without a stated total, a repeated posting is the only sign that the board moved.
    fn complete(&self) -> bool {
        self.partial
            || match self.total {
                Some(n) => n == self.jobs.len() as u64,
                None => self.repeats == 0,
            }
    }
    fn nearly(&self) -> bool {
        self.total.is_none_or(|n| near(self.jobs.len() as u64, n))
    }
    pub fn finish(mut self) -> Result<Self> {
        if !self.complete() {
            ensure!(
                self.nearly(),
                "partial board: {} of {} postings",
                self.jobs.len(),
                self.total.unwrap_or(0)
            );
            self.partial = true;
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

/// Read one Workday search to its end. `total` is the number of jobs it states.
async fn workday_search<T: Transport>(
    s: &Session<'_, T>,
    all: &mut Listing,
    facets: Value,
) -> Result<Value> {
    let (api, public) = workday_bases(&s.e.board)?;
    let (start, mut rows) = (all.jobs.len(), 0);
    let (mut total, mut groups) = (None, Value::Null);
    loop {
        let body = json!({"appliedFacets":facets,"limit":20,"offset":rows,"searchText":""});
        let v = s.json(&format!("{api}/jobs"), Some(&body)).await?;
        // Only the first page carries the real total; later pages may report 0.
        let want = match total {
            Some(n) => n,
            None => {
                groups = v["facets"].clone();
                v["total"].as_u64().context("total")?
            }
        };
        total = Some(want);
        ensure!(want <= MAX_LISTED, "partial board: above {MAX_LISTED} jobs");
        if want == WORKDAY_CAP {
            return Ok(json!({"capped":groups}));
        }
        let page = workday_page(&v, &public)?;
        rows += page.len();
        if want == 0 && start > 0 || !all.take(page, start, rows, want)? {
            return Ok(json!({"total":want}));
        }
    }
}
/// A filter that puts every job in exactly one group, with each group below the cap.
/// Two filters must agree on the number of jobs before that number is trusted.
fn workday_groups(facets: &Value) -> Result<(String, Vec<String>, u64)> {
    fn flat<'a>(v: &'a Value, out: &mut Vec<&'a Value>) {
        for f in v.as_array().into_iter().flatten() {
            if f["facetParameter"].is_string() {
                out.push(f);
                flat(&f["values"], out);
            }
        }
    }
    let mut all = vec![];
    flat(facets, &mut all);
    let counts = |f: &Value| -> Vec<u64> {
        let values = f["values"].as_array().into_iter().flatten();
        values.filter_map(|x| x["count"].as_u64()).collect()
    };
    let sum = |f: &Value| counts(f).iter().sum::<u64>();
    let usable = all.iter().filter(|f| {
        let (c, n) = (counts(f), sum(f));
        n >= WORKDAY_CAP
            && c.iter().all(|x| *x < WORKDAY_CAP)
            && all.iter().filter(|g| sum(g) == n).count() > 1
    });
    let f = usable
        .min_by_key(|f| counts(f).len())
        .context("partial board: Workday count cap reached and no filter splits the board")?;
    let ids = f["values"].as_array().into_iter().flatten();
    Ok((
        val(&f["facetParameter"]),
        ids.map(|x| val(&x["id"])).collect(),
        sum(f),
    ))
}

/// Jobs that open or close during a scan shift the pages. A second reading usually finds the board at rest.
async fn list<T: Transport>(s: &Session<'_, T>) -> Result<Listing> {
    let first = read_board(s).await?;
    if first.complete() || !first.nearly() {
        return first.finish();
    }
    warn!(i = s.e.i, listed = first.jobs.len(), total = ?first.total, repeats = first.repeats, "count differs, reading again");
    read_board(s).await?.finish()
}
async fn read_board<T: Transport>(s: &Session<'_, T>) -> Result<Listing> {
    let mut all = Listing::default();
    match s.e.platform.as_str() {
        "Workday" => {
            let first = workday_search(s, &mut all, json!({})).await?;
            all.total = first["total"].as_u64();
            if all.total.is_none() {
                let (name, ids, total) = workday_groups(&first["capped"])?;
                ensure!(
                    total <= MAX_LISTED,
                    "partial board: above {MAX_LISTED} jobs"
                );
                for id in ids {
                    let part = workday_search(s, &mut all, json!({name.as_str():[id]})).await?;
                    ensure!(part["total"].is_u64(), "partial board: group at the cap");
                }
                all.total = Some(total);
            }
        }
        "Oracle Recruiting Cloud" => {
            let (public, site) = oracle_site(&s.e.board)?;
            let origin = format!("https://{}", host(&s.e.board).context("host")?);
            let mut rows = 0;
            loop {
                let v = s.json(&format!(
                    "{origin}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations&finder=findReqs;siteNumber={site},limit=100,offset={},sortBy=POSTING_DATES_DESC",
                    rows
                ), None).await?;
                let v = &v["items"][0];
                let total = v["TotalJobsCount"].as_u64().context("TotalJobsCount")?;
                // The first page states what this scan must find, also when the board changes meanwhile.
                let total = *all.total.get_or_insert(total);
                ensure!(
                    total <= MAX_LISTED,
                    "partial board: above {MAX_LISTED} jobs"
                );
                let page = oracle_page(v, &public)?;
                rows += page.len();
                if !all.take(page, 0, rows, total)? {
                    break;
                }
            }
        }
        "iCIMS" => {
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
        _ => return portals::list(s).await,
    }
    Ok(all)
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
/// The requisition number after the title stays fixed when the title is edited.
/// A few jobs have none and end in "_-1". The address identifies those.
fn workday_id(path: &str) -> &str {
    let id = path.rsplit(['_', '/']).next().unwrap_or("");
    if id.starts_with('-') {
        return "";
    }
    id
}
fn workday_page(v: &Value, public: &str) -> Result<Vec<Job>> {
    let items = v["jobPostings"].as_array().context("jobPostings")?;
    items
        .iter()
        .map(|j| {
            // A posting without a page of its own is still a posting.
            let path = j["externalPath"].as_str().unwrap_or("");
            ensure!(
                path.is_empty() || path.starts_with("/job/"),
                "unexpected Workday path"
            );
            Ok(Job {
                posting_id: workday_id(path).to_owned(),
                id_source: Some("url".into()),
                title: val(&j["title"]),
                detail: if path.is_empty() {
                    String::new()
                } else {
                    format!("{public}{path}")
                },
                // "3 Locations" names no place; the description page lists them.
                location: opt(&j["locationsText"]).filter(|l| !l.ends_with(" Locations")),
                dates: pair("workday.postedOn", &j["postedOn"]),
                ..Job::default()
            })
        })
        .collect()
}
/// One raw source date, kept with the name of the field it came from. `rules.py` decides what it proves.
fn pair(field: &str, v: &Value) -> Vec<(String, String)> {
    opt(v).map(|v| (field.to_owned(), v)).into_iter().collect()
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
            let id = id_of(&j["Id"]);
            Ok(Job {
                detail: portals::address(&id, |id| format!("{public}/job/{id}")),
                posting_id: id.clone(),
                title: val(&j["Title"]),
                location: opt(&j["PrimaryLocation"]),
                explicit_us: Some(oracle_us(j)),
                requisition: Some(id).filter(|id| !id.is_empty()),
                department: opt(&j["Department"]),
                work_arrangement: opt(&j["WorkplaceType"]),
                dates: pair("oracle.PostedDate", &j["PostedDate"]),
                ..Job::default()
            })
        })
        .collect()
}
pub fn css(s: &str) -> Selector {
    Selector::parse(s).expect("static selector")
}
pub fn text(e: ElementRef) -> String {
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
        let id = match seg[..] {
            ["", "jobs", id, _, "job"] => id,
            _ => "",
        };
        ensure!(u.host_str() == base.host_str(), "off-board iCIMS link {u}");
        let h3 = a.select(&css("h3")).next().context("iCIMS title")?;
        let card = a
            .ancestors()
            .filter_map(ElementRef::wrap)
            .find(|e| e.value().classes().any(|c| c == "iCIMS_JobCardItem"));
        // The last field named "Location" holds the place, such as US-CA-Fresno. Others name a building.
        let (tag, dt, dd) = (css(".iCIMS_JobHeaderTag"), css("dt"), css("dd"));
        let place = card.and_then(|c| {
            c.select(&tag)
                .filter(|t| t.select(&dt).any(|x| text(x).contains("Location")))
                .last()
                .and_then(|t| t.select(&dd).next().map(text))
        });
        jobs.push(Job {
            posting_id: id.to_owned(),
            id_source: Some("url".into()),
            title: text(h3),
            detail: u.to_string(),
            location: place.filter(|p| !p.is_empty()),
            ..Job::default()
        });
    }
    Ok((page, of, jobs))
}

// ---------------------------------------------------------------- details

/// Fill in the description, location and date fields that the list does not carry.
async fn detail<T: Transport>(s: &Session<'_, T>, j: &mut Job) -> Result<()> {
    match s.e.platform.as_str() {
        "Workday" => {
            let (api, public) = workday_bases(&s.e.board)?;
            let path = j.detail.strip_prefix(&public).context("Workday path")?;
            let v = s.json(&format!("{api}{path}"), None).await?;
            j.entity = opt(&v["hiringOrganization"]["name"]);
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
        "iCIMS" => {
            let r = expect_ok(
                s.fetch(&format!("{}?in_iframe=1", j.detail), None).await?,
                s.e,
            )?;
            icims_detail(&String::from_utf8_lossy(&r.body), j)
        }
        _ => portals::detail(s, j).await,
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
    // Only the primary country is structured. `rules.py` reads the other places from the text.
    j.explicit_us = Some(v["country"]["descriptor"] == "United States of America");
    j.requisition = opt(&v["jobReqId"]);
    j.employment_type = opt(&v["timeType"]);
    j.work_arrangement = opt(&v["remoteType"]);
    j.dates = pair("workday.postedOn", &v["postedOn"]);
    j.dates.extend(pair("workday.startDate", &v["startDate"]));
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
    j.entity = opt(&v["LegalEmployer"]);
    j.dates.extend(pair(
        "oracle.ExternalPostedStartDate",
        &v["ExternalPostedStartDate"],
    ));
    Ok(())
}
fn icims_detail(html: &str, j: &mut Job) -> Result<()> {
    portals::json_ld(html, "icims.datePosted", j)?;
    let doc = Html::parse_document(html);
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
pub fn weekly_turn(id: &str, day: i64) -> bool {
    id.bytes().map(i64::from).sum::<i64>() % 7 == day % 7
}

/// Descriptions already read by an interrupted run, saved one by one in the checkpoint queue.
pub struct Saved<'a> {
    pub pool: &'a SqlitePool,
    pub key: &'a str,
}
impl Saved<'_> {
    pub async fn load(&self) -> Result<HashMap<String, Job>> {
        let rows: Vec<(String, String)> = sqlx::query_as("SELECT pid,job FROM details WHERE k=?")
            .bind(self.key)
            .fetch_all(self.pool)
            .await?;
        let rows = rows.into_iter();
        rows.map(|(id, job)| Ok((id, serde_json::from_str(&job)?)))
            .collect()
    }
    pub async fn store(&self, j: &Job) -> Result<()> {
        sqlx::query("INSERT OR REPLACE INTO details VALUES(?,?,?)")
            .bind(self.key)
            .bind(j.key())
            .bind(serde_json::to_string(j)?)
            .execute(self.pool)
            .await?;
        Ok(())
    }
}
/// Descriptions to read per employer and run. The rest follow on later runs.
pub fn detail_budget() -> Result<usize> {
    match env::var("SCOUT_MAX_DETAILS") {
        Err(_) => Ok(200),
        Ok(s) => {
            let n = s.parse().ok().filter(|n| *n <= 5_000);
            n.context("SCOUT_MAX_DETAILS must be a number from 0 to 5000")
        }
    }
}
/// Dated by the list inside the calendar window, or a day before it. `rules.py` decides the exact window.
fn recent(j: &Job) -> bool {
    let labels = ["posted today", "posted yesterday", "posted 1 day ago"];
    let first = chrono::Utc::now().date_naive() - chrono::Days::new(2);
    let day = |v: &str| {
        let iso = v.get(..10).unwrap_or("");
        chrono::NaiveDate::parse_from_str(iso, "%Y-%m-%d")
            .or_else(|_| chrono::NaiveDate::parse_from_str(v, "%b %d, %Y"))
            .ok()
    };
    j.dates.iter().any(|(_, v)| {
        labels.contains(&v.to_lowercase().as_str()) || day(v).is_some_and(|d| d >= first)
    })
}

/// The titles and skills that decide which descriptions are read, and in what order. `match.py` reads the same file.
#[derive(Deserialize)]
pub struct Focus {
    titles: Vec<String>,
    not_titles: Vec<String>,
    unrelated: Vec<String>,
    licensed: Vec<String>,
    related: Vec<String>,
    skills: HashMap<String, Value>,
    duties: HashMap<String, Value>,
    searches: Vec<String>,
}
pub static FOCUS: std::sync::LazyLock<Focus> = std::sync::LazyLock::new(|| {
    let file = std::fs::read("matching.json").expect("matching.json");
    serde_json::from_slice(&file).expect("matching.json")
});
fn words(s: &str) -> String {
    let s = s.to_lowercase();
    let parts = s.split(|c: char| !c.is_alphanumeric());
    let parts: Vec<&str> = parts.filter(|w| !w.is_empty()).collect();
    format!(" {} ", parts.join(" "))
}
impl Focus {
    fn wants(&self, title: &str) -> bool {
        let title = words(title);
        let any = |list: &[String]| list.iter().any(|t| title.contains(&words(t)));
        any(&self.titles) && !any(&self.not_titles)
    }
    /// False only for a clearly unrelated occupation, such as nursing. `relevant` in match.py is the same rule.
    fn relevant(&self, title: &str) -> bool {
        let t = words(title);
        let names = |list: &[String]| list.iter().any(|x| t.contains(&words(x)));
        // The licence is mandatory, whatever else the title names.
        if names(&self.licensed) {
            return false;
        }
        // Names of one or two letters, such as R or C++, say nothing in a title.
        let keys = self.skills.keys().chain(self.duties.keys());
        let mut near = self.related.iter().chain(keys).map(|x| words(x));
        !names(&self.unrelated)
            || self.wants(title)
            || near.any(|x| x.chars().count() > 4 && t.contains(&x))
    }
}
/// Jobs whose full text matches one of the wanted skills, by the portal's own search: best page per term.
async fn skill_hits<T: Transport>(s: &Session<'_, T>) -> Result<HashSet<String>> {
    let (api, public) = workday_bases(&s.e.board)?;
    let mut hits = HashSet::new();
    for term in &FOCUS.searches {
        let body = json!({"appliedFacets":{},"limit":20,"offset":0,"searchText":term});
        let v = s.json(&format!("{api}/jobs"), Some(&body)).await?;
        hits.extend(workday_page(&v, &public)?.iter().map(Job::key));
    }
    Ok(hits)
}

/// Scan the whole board, then read descriptions that are not stored yet.
/// Fields left null mean "not read in this run" and keep their stored value.
pub async fn collect<T: Transport>(
    t: &T,
    e: &Employer,
    gate: &Gate,
    policy: RetryPolicy,
    known: &HashSet<(i64, String)>,
    budget: usize,
    saved: Option<Saved<'_>>,
) -> Result<Value> {
    let s = Session::open(t, e, gate, policy).await?;
    let mut all = list(&s)
        .await
        .with_context(|| format!("employer {}: board scan", e.i))?;
    let day = chrono::Utc::now().timestamp() / 86_400;
    let stored = |j: &Job| known.contains(&(e.i, j.key()));
    let mut earlier = match &saved {
        Some(s) => s.load().await?,
        None => HashMap::new(),
    };
    for j in &mut all.jobs {
        if let Some(done) = earlier.remove(&j.key()) {
            *j = done;
        } else if stored(j)
            && ["Workday", "iCIMS", "Avature", "City of Hope site"].contains(&e.platform.as_str())
        {
            // The job page names the places better than the list. Keep what was stored from it.
            j.location = None;
        }
    }
    let unrelated = |j: &Job| !FOCUS.relevant(&j.title);
    let set_aside = all.jobs.iter().filter(|j| unrelated(j)).count();
    let mut todo: Vec<&mut Job> = all
        .jobs
        .iter_mut()
        // A job without its own page has only what the list shows.
        // Nothing is gained from the text of a job abroad.
        .filter(|j| j.description.is_none() && !j.detail.is_empty())
        .filter(|j| j.explicit_us != Some(false) && !unrelated(j))
        .filter(|j| !stored(j) || weekly_turn(&j.key(), day))
        .collect();
    // On a shared board without known entities, only relevant jobs are worth the question who hires.
    if !e.review.is_empty() && e.entities.is_empty() {
        todo.retain(|j| FOCUS.wants(&j.title));
    }
    let mut hits = HashSet::new();
    if e.platform == "Workday" && todo.len() > budget && budget > 0 {
        match skill_hits(&s).await {
            Ok(found) => hits = found,
            Err(x) => warn!(i = e.i, error = %format!("{x:#}"), "no skill search"),
        }
    }
    todo.sort_by_cached_key(|j| {
        let (title, skill) = (FOCUS.wants(&j.title), hits.contains(&j.key()));
        let rank = match (title || skill, recent(j)) {
            (true, true) => 0,
            (true, false) => 1,
            (false, true) => 2,
            _ => 3,
        };
        // New jobs first, and a fitting title before a fitting text.
        (stored(j), rank, !title)
    });
    todo.truncate(budget);
    let wanted = todo.len();
    let mut read = 0;
    for j in todo {
        match detail(&s, j).await {
            Ok(()) => {
                read += 1;
                if let Some(s) = &saved {
                    s.store(j).await?;
                }
            }
            Err(x) => {
                warn!(i = e.i, id = j.key(), error = %format!("{x:#}"), "no description");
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
        repeats = all.repeats,
        partial = all.partial,
        read,
        wanted,
        set_aside,
        "board"
    );
    Ok(
        json!({"i":e.i,"time":chrono::Utc::now().to_rfc3339(),"jobs":all.jobs,
        "board":{"declared_total":all.total,"pages":all.pages,"partial":all.partial}}),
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
        let r = collect(&m, &employer(i), &g, FAST, &known, 200, None).await;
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
        assert_eq!(
            v["board"],
            json!({"declared_total":45,"pages":3,"partial":false})
        );
        assert_eq!(calls, 4 + unread);
        let j = &v["jobs"][44];
        assert_eq!(j["description"], "<p>Duties</p>");
        assert_eq!(j["explicit_us"], true);
        assert_eq!(j["dates"], json!([["workday.startDate", "2026-12-11"]]));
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
                vec![robots(), workday(0..20, 45), workday(0..20, 0)],
                "page 2 repeated an earlier page",
            ),
            (vec![robots(), workday(0..20, 2000)], "count cap reached"),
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
    #[test]
    fn workday_identifiers() {
        assert_eq!(workday_id("/job/Campus/Dean-of-Arts_JR100-1"), "JR100-1");
        assert_eq!(workday_id("/job/Tampa/Nurse_-1"), "");
        assert_eq!(workday_id("/job/Tampa/Nurse"), "Nurse");
    }
    #[tokio::test]
    async fn workday_jobs_without_a_number_do_not_fail_the_board() {
        let page = || {
            ok(&json!({"total":4,"jobPostings":[
                {"title":"Clerk","externalPath":"/job/Tampa/Clerk_-1"},
                {"title":"Clerk","externalPath":"/job/Ocala/Clerk_-1"},
                {"title":"Cook","locationsText":"Tampa"},
                {"title":"Cook","locationsText":"Tampa"}]}))
        };
        let script = vec![
            status(404, &[]),
            page(),
            workday_body("a"),
            workday_body("b"),
        ];
        let (r, calls) = run(18, script, &[]).await;
        let r = r.unwrap();
        let jobs = r["jobs"].as_array().unwrap();
        assert_eq!((jobs.len(), calls), (4, 4));
        assert!(jobs.iter().all(|j| j["posting_id"] == ""));
        // A stored description is found again by the address. Both jobs may be due for their weekly read.
        let base = "https://williammary.wd12.myworkdayjobs.com";
        let known: Vec<String> = jobs[..2]
            .iter()
            .map(|j| j["detail"].as_str().unwrap().to_owned())
            .collect();
        assert!(known.iter().all(|u| u.starts_with(base)));
        let known: HashSet<(i64, String)> = known.into_iter().map(|u| (18, u)).collect();
        let m = Mock::new(vec![status(404, &[]), page()]);
        let g = gate(Duration::from_millis(1));
        let v = collect(&m, &employer(18), &g, FAST, &known, 0, None).await;
        assert!(v.unwrap()["jobs"][0]["location"].is_null());
    }
    #[tokio::test]
    async fn a_capped_workday_board_is_read_group_by_group() {
        let facet = |name: &str, counts: &[u64]| {
            let values: Vec<Value> = counts
                .iter()
                .enumerate()
                .map(|(n, c)| json!({"id":format!("{name}{n}"),"count":c}))
                .collect();
            json!({"facetParameter":name,"values":values})
        };
        // The location filter counts some jobs twice, so its sum stands alone.
        let groups = json!([
            facet("timeType", &[2500, 10]),
            facet("family", &[1500, 1000, 10]),
            {"facetParameter":"place","values":[facet("city", &[1900, 900])]}
        ]);
        let (name, ids, total) = workday_groups(&groups).unwrap();
        assert_eq!((name.as_str(), ids.len(), total), ("family", 3, 2510));
        assert!(workday_groups(&json!([facet("family", &[1500, 1000])])).is_err());
        // Two groups of 1,000 jobs, 20 per page, after the capped first page.
        let first = || {
            let jobs = json!([{"title":"T","externalPath":"/job/S/T_0-1"}]);
            ok(
                &json!({"total":2000,"jobPostings":jobs,"facets":[facet("a", &[1000, 1000]), facet("b", &[1000, 1000])]}),
            )
        };
        let pages = |from: usize| {
            (0..50).map(move |n| {
                workday(
                    from + n * 20..from + (n + 1) * 20,
                    if n == 0 { 1000 } else { 0 },
                )
            })
        };
        let known: Vec<String> = (0..2000).map(|n| format!("{n}-1")).collect();
        let known: HashSet<(i64, String)> = known.into_iter().map(|p| (18, p)).collect();
        let mut script = vec![status(404, &[]), first()];
        script.extend(pages(0).chain(pages(1000)));
        let (m, g) = (Mock::new(script), gate(Duration::from_nanos(1)));
        let v = collect(&m, &employer(18), &g, FAST, &known, 0, None).await;
        let v = v.unwrap();
        assert_eq!(v["jobs"].as_array().unwrap().len(), 2000);
        assert_eq!(
            v["board"],
            json!({"declared_total":2000,"pages":100,"partial":false})
        );
        // A group that repeats jobs of another group is no clean split: read again, then partial.
        let mut script = vec![status(404, &[])];
        for _ in 0..2 {
            script.push(first());
            script.extend(pages(0).chain(pages(990)).chain([workday(0..0, 0)]));
        }
        let (m, g) = (Mock::new(script), gate(Duration::from_nanos(1)));
        let v = collect(&m, &employer(18), &g, FAST, &known, 0, None).await;
        let v = v.unwrap();
        assert_eq!(v["jobs"].as_array().unwrap().len(), 1990);
        assert_eq!(v["board"]["partial"], true);
        // A portal that ignores the filter shows the first group again.
        let mut script = vec![status(404, &[]), first()];
        script.extend(pages(0).chain(pages(0)));
        let (m, g) = (Mock::new(script), gate(Duration::from_nanos(1)));
        let r = collect(&m, &employer(18), &g, FAST, &known, 0, None).await;
        assert!(msg(r).contains("repeated an earlier page"));
    }
    /// Pages of 20 postings of employer 79, after robots.txt. Only the first page states the total.
    async fn capital_one(passes: &[(u64, Vec<u64>)]) -> (Result<Value>, usize) {
        let mut script = vec![status(404, &[])];
        for (total, ids) in passes {
            let mut pages: Vec<&[u64]> = ids.chunks(20).collect();
            pages.push(&[]);
            script.extend(pages.iter().enumerate().map(|(n, page)| {
                let jobs: Vec<Value> = page
                    .iter()
                    .map(|id| json!({"title":"T","externalPath":format!("/job/S/T_R{id}")}))
                    .collect();
                ok(&json!({"total":if n == 0 { *total } else { 0 },"jobPostings":jobs}))
            }));
        }
        let (m, g) = (Mock::new(script), gate(Duration::from_nanos(1)));
        let r = collect(&m, &employer(79), &g, FAST, &HashSet::new(), 0, None).await;
        (r, m.calls.load(Ordering::SeqCst))
    }
    #[tokio::test]
    async fn a_posting_repeated_on_page_90_does_not_refuse_the_board() {
        // cal-day01, 14 December 2026: R1001715 ended page 89 and came again on page 90.
        // The numbers before and after it and the total are made up.
        let (last, end) = (1_001_715, 1_001_746);
        let from = last + 1 - 89 * 20;
        let shifted = (from..=last).chain(last..end).collect();
        let total = end - from;
        let (r, calls) = capital_one(&[(total, shifted)]).await;
        let v = r.unwrap();
        let jobs = v["jobs"].as_array().unwrap();
        let same = jobs.iter().filter(|j| j["posting_id"] == "R1001715");
        assert_eq!((jobs.len() as u64, same.count()), (total, 1));
        assert_eq!(
            v["board"],
            json!({"declared_total":total,"pages":91,"partial":false})
        );
        assert_eq!(calls, 92, "no second reading when the count is right");
    }
    #[tokio::test]
    async fn a_count_that_differs_is_read_once_more() {
        // A job closed during the first reading, so another one slipped past. The second is clean.
        let short = || (100, (0..40).chain(41..100).collect());
        let (r, _) = capital_one(&[short(), (99, (1..100).collect())]).await;
        let v = r.unwrap();
        assert_eq!(v["jobs"].as_array().unwrap().len(), 99);
        assert_eq!(
            v["board"],
            json!({"declared_total":99,"pages":5,"partial":false})
        );
        // Still one short: a partial list.
        let v = capital_one(&[short(), short()]).await.0.unwrap();
        assert_eq!(v["jobs"].as_array().unwrap().len(), 99);
        assert_eq!(
            v["board"],
            json!({"declared_total":100,"pages":5,"partial":true})
        );
        // Far from the stated number: refused, without a second reading.
        let (r, calls) = capital_one(&[(100, (0..90).collect()), (100, vec![])]).await;
        assert!(msg(r).contains("is empty after 90 postings"));
        assert_eq!(calls, 7);
    }
    #[tokio::test]
    async fn an_interrupted_run_keeps_the_descriptions_it_read() {
        let opts = sqlx::sqlite::SqliteConnectOptions::new().in_memory(true);
        let pool = sqlx::sqlite::SqlitePoolOptions::new().max_connections(1);
        let pool = pool.connect_with(opts).await.unwrap();
        init_queue(&pool).await.unwrap();
        let (e, g, none) = (employer(18), gate(Duration::from_millis(1)), HashSet::new());
        let saved = || {
            Some(Saved {
                pool: &pool,
                key: "r1/18",
            })
        };
        let start = || vec![status(404, &[]), workday(0..3, 3)];
        // The first run reads two of three descriptions and then stops.
        // More jobs than it may read, so it first asks the portal for each wanted skill.
        let mut script = start();
        script.extend(FOCUS.searches.iter().map(|_| workday(0..3, 3)));
        script.extend([workday_body("one"), workday_body("two")]);
        collect(&Mock::new(script), &e, &g, FAST, &none, 2, saved())
            .await
            .unwrap();
        let mut script = start();
        script.push(workday_body("three"));
        let m = Mock::new(script);
        let v = collect(&m, &e, &g, FAST, &none, 2, saved()).await.unwrap();
        assert_eq!(m.calls.load(Ordering::SeqCst), 3);
        let read: Vec<&Value> = v["jobs"].as_array().unwrap().iter().collect();
        let read: Vec<&str> = read
            .iter()
            .map(|j| j["description"].as_str().unwrap())
            .collect();
        assert_eq!(read, ["one", "two", "three"]);
    }
    #[test]
    fn only_clearly_unrelated_titles_are_set_aside() {
        // test_match.py checks the same file, so both languages must agree.
        let cases: Value = serde_json::from_str(include_str!("../title_cases.json")).unwrap();
        for (title, want) in cases.as_object().unwrap() {
            assert_eq!(FOCUS.relevant(title), want.as_bool().unwrap(), "{title}");
        }
    }
    #[test]
    fn jobs_recent_are_read_first() {
        let job = |label: &str| Job {
            dates: pair("workday.postedOn", &json!(label)),
            ..Job::default()
        };
        assert!(recent(&job("Posted Today")) && recent(&job("Posted Yesterday")));
        assert!(!recent(&job("Posted 2 Days Ago")) && !recent(&Job::default()));
        let today = chrono::Utc::now();
        assert!(recent(&job(&today.to_rfc3339())) && !recent(&job("2020-01-01")));
        assert!(recent(&job(&today.format("%b %d, %Y").to_string())));
    }
    #[tokio::test]
    async fn recent_jobs_with_fitting_titles_or_text_are_read_first() {
        let job = |n: u32, title: &str, label: &str| json!({"title":title,"externalPath":format!("/job/S/T_{n}-1"),"postedOn":label});
        let list = |jobs: Vec<Value>| ok(&json!({"total":jobs.len(),"jobPostings":jobs}));
        let all = vec![
            job(1, "Clerk", "Posted 9 Days Ago"),
            job(2, "Clerk", "Posted Today"),
            job(3, "Data Analyst", "Posted 9 Days Ago"),
            job(4, "Planner", "Posted Today"),
            job(5, "Senior Data Analyst", "Posted Yesterday"),
            job(6, "Behavior Analyst", "Posted 9 Days Ago"),
            job(7, "Registered Nurse", "Posted Today"),
        ];
        let mut script = vec![status(404, &[]), list(all)];
        script.extend(
            FOCUS
                .searches
                .iter()
                .map(|_| list(vec![job(4, "Planner", "Posted Today")])),
        );
        script.extend((0..4).map(|n| workday_body(&n.to_string())));
        let (m, g, none) = (Mock::new(script), gate(FAST.backoff), HashSet::new());
        let v = collect(&m, &employer(18), &g, FAST, &none, 4, None).await;
        let v = v.unwrap();
        let order = [5, 4, 3, 2].map(|id| v["jobs"][id - 1]["description"].as_str().unwrap());
        assert_eq!(order, ["0", "1", "2", "3"]);
        // With room for every job, a clearly unrelated title is listed but its text is not asked for.
        let two = vec![
            job(1, "Registered Nurse", "Posted Today"),
            job(2, "Clerk", ""),
        ];
        let script = vec![status(404, &[]), list(two), workday_body("read")];
        let (m, g) = (Mock::new(script), gate(FAST.backoff));
        let v = collect(&m, &employer(18), &g, FAST, &none, 200, None).await;
        let v = v.unwrap();
        assert!(v["jobs"][0]["description"].is_null() && v["jobs"][1]["description"] == "read");
        // A shared board without known entities gives up only the jobs that could matter.
        let mut e = employer(18);
        e.review = "Confirm the company".into();
        let two = vec![job(1, "Clerk", ""), job(2, "Data Analyst", "")];
        let script = vec![status(404, &[]), list(two), workday_body("read")];
        let (m, g) = (Mock::new(script), gate(FAST.backoff));
        let v = collect(&m, &e, &g, FAST, &none, 200, None).await.unwrap();
        assert!(v["jobs"][0]["description"].is_null() && v["jobs"][1]["description"] == "read");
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
        let (r, calls) = run(8, vec![status(404, &[]), list, detail(), detail()], &[]).await;
        let v = r.unwrap();
        assert_eq!(
            calls, 3,
            "a job abroad is listed, and its page is not asked for"
        );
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
        // A job opens during the scan: the last posting of page 1 moves to page 2 and the total grows.
        let page = |total: u32, ids: std::ops::Range<u32>| {
            let items: Vec<Value> = ids.map(|n| item(&n.to_string(), "IN")).collect();
            ok(&json!({"items":[{"TotalJobsCount":total,"requisitionList":items}]}))
        };
        let script = vec![status(404, &[]), page(150, 0..100), page(151, 99..150)];
        let v = run(8, script, &[]).await.0.unwrap();
        assert_eq!(v["jobs"].as_array().unwrap().len(), 150);
        assert_eq!(
            v["board"],
            json!({"declared_total":150,"pages":2,"partial":false})
        );
        // A hostile identifier never reaches a URL. The job is kept without its page.
        let bad =
            ok(&json!({"items":[{"TotalJobsCount":1,"requisitionList":[item("1,x=\"","US")]}]}));
        let (r, calls) = run(8, vec![status(404, &[]), bad], &[]).await;
        assert_eq!((&r.unwrap()["jobs"][0]["detail"], calls), (&json!(""), 2));
    }
    #[tokio::test]
    async fn icims_pages_and_detail() {
        let page = |n: u32, of: u32, id: u32| {
            html(&format!(
                r#"<h2 class="iCIMS_SubHeader_Jobs">Search Results
 Page {n} of {of}</h2><ul class="iCIMS_JobsTable"><li class="iCIMS_JobCardItem">
<div class="iCIMS_JobHeaderTag"><dt>Location : Name</dt><dd>Main Hospital</dd></div>
<div class="iCIMS_JobHeaderTag"><dt>Location</dt><dd><span> US-CA-Fresno</span></dd></div><div class="title">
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
        let first = icims_page(
            &String::from_utf8_lossy(&page(1, 1, 1).unwrap().body),
            &employer(61).board,
        );
        assert_eq!(
            first.unwrap().2[0].location.as_deref(),
            Some("US-CA-Fresno")
        );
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
        // Without a sitemap nothing proves the count, so a repeated posting leaves a partial list.
        let known = ["1"].map(|p| (61, p.to_owned())).into();
        let mut twice = vec![gone()];
        for _ in 0..2 {
            let two = String::from_utf8(page(2, 2, 1).unwrap().body).unwrap();
            let two =
                two.replace("</ul>", "") + &String::from_utf8(page(2, 2, 2).unwrap().body).unwrap();
            twice.extend([gone(), page(1, 2, 1), html(&two)]);
        }
        let (m, g) = (Mock::new(twice), gate(Duration::from_millis(1)));
        let v = collect(&m, &employer(61), &g, FAST, &known, 0, None).await;
        let v = v.unwrap();
        assert_eq!(v["jobs"].as_array().unwrap().len(), 2);
        assert_eq!(v["board"]["partial"], true);
        let blocked = vec![gone(), gone(), html("<title>Verify you are human</title>")];
        assert!(msg(run(61, blocked, &[]).await.0).contains("marker missing"));
    }
}
