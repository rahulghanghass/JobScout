//! Job pages named in a public sitemap, for employers whose job search refuses programs while robots.txt
//! permits the sitemap and the pages. The list is partial: it adds jobs and never removes one.
//! The first challenge or refusal ends the reading. What was read before it is kept, and the refusal is recorded.
use super::boards::{css, text, weekly_turn, Saved, Session};
use super::*;
use scraper::{ElementRef, Html};

/// Marks the stored addresses of jobs that belong to another unit of the same portal.
/// shortcut: they are never read again, so after a change of `units` start a new folder.
pub const OUTSIDE: &str = "out of scope: ";

/// `(last change, address)` of every job page: `/jobs/<name>` on the host of the sitemap, newest first.
fn addresses(xml: &str, sitemap: &str) -> Result<Vec<(String, String)>> {
    let base = Url::parse(sitemap)?;
    let doc = Html::parse_document(xml);
    let field = |u: ElementRef, name: &str| u.select(&css(name)).next().map(text);
    let mut found = Vec::new();
    for u in doc.select(&css("url")) {
        let Ok(url) = Url::parse(&field(u, "loc").unwrap_or_default()) else {
            continue;
        };
        let parts: Vec<&str> = url.path_segments().into_iter().flatten().collect();
        if url.host_str() == base.host_str()
            && url.query().is_none()
            && matches!(parts[..], ["jobs", name] if !["", "search"].contains(&name))
        {
            found.push((field(u, "lastmod").unwrap_or_default(), url.to_string()));
        }
    }
    found.sort_by(|a, b| b.cmp(a));
    found.dedup_by(|a, b| a.1 == b.1);
    Ok(found)
}
/// The number in `/jobs/<number>-<title>`.
fn number(url: &str) -> Option<u64> {
    let (id, _) = url.rsplit('/').next()?.split_once('-')?;
    id.parse().ok()
}
/// Numbers missing between the 50 newest. Such a job closed, or the sitemap does not show it.
fn gaps(mut ids: Vec<u64>) -> Vec<(u64, u64)> {
    ids.sort_unstable_by(|a, b| b.cmp(a));
    ids.truncate(50);
    let pairs = ids.windows(2).filter(|w| w[0] > w[1] + 1);
    pairs.map(|w| (w[1] + 1, w[0] - 1)).collect()
}
/// A challenge can also come with HTTP 200.
fn challenged(html: &str) -> bool {
    let marks = ["cf_chl", "challenge-platform", "awswaf", "just a moment"];
    let html = html.to_lowercase();
    marks.iter().any(|m| html.contains(m))
}
async fn page<T: Transport>(s: &Session<'_, T>, j: &mut Job) -> Result<()> {
    let body = expect_ok(s.fetch(&j.detail, None).await?, s.e)?.body;
    parse(&String::from_utf8_lossy(&body), s.e, j)
}
fn parse(html: &str, e: &Employer, j: &mut Job) -> Result<()> {
    let v = match portals::json_ld(html, "pageup.datePosted", j) {
        Ok(v) => v,
        Err(_) if challenged(html) => bail!(Refused {
            status: 200,
            message: format!("employer {}: browser challenge instead of the page", e.i),
        }),
        Err(x) => return Err(x),
    };
    let title = val(&v["title"]);
    j.title = title.split_whitespace().collect::<Vec<_>>().join(" ");
    ensure!(!j.title.is_empty(), "job title missing");
    let doc = Html::parse_document(html);
    let field = |label: &str| {
        let icon = css(&format!(
            r#".job-component-icon-and-text i[title="{label}"]"#
        ));
        let item = doc
            .select(&icon)
            .next()?
            .parent()
            .and_then(ElementRef::wrap);
        item.map(text).filter(|t| !t.is_empty())
    };
    j.requisition = field("Requisition identifier");
    j.department = field("College/Office");
    Ok(())
}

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
    let xml = expect_ok(s.fetch(&e.sitemap, None).await?, e)?.body;
    let mut pages = addresses(&String::from_utf8_lossy(&xml), &e.sitemap)?;
    ensure!(
        !pages.is_empty(),
        "employer {}: no job address in the sitemap",
        e.i
    );
    let gaps = gaps(pages.iter().filter_map(|(_, u)| number(u)).collect());
    if !gaps.is_empty() {
        warn!(i = e.i, missing = ?gaps, "job numbers missing from the sitemap");
    }
    let mut earlier = match &saved {
        Some(s) => s.load().await?,
        None => HashMap::new(),
    };
    let restored = earlier.len();
    let day = chrono::Utc::now().timestamp() / 86_400;
    let job = |url: &str| Job {
        posting_id: number(url).map(|n| n.to_string()).unwrap_or_default(),
        id_source: Some("url".into()),
        detail: url.to_owned(),
        ..Job::default()
    };
    let stored = |j: &Job| known.contains(&(e.i, j.key()));
    // New pages before those due for their weekly reading.
    pages.sort_by_cached_key(|(_, url)| stored(&job(url)));
    let (total, mut jobs, mut links) = (pages.len(), Vec::new(), Vec::new());
    let (mut asked, mut read, mut refused) = (0, 0, None);
    for (_, url) in &pages {
        if known.contains(&(e.i, format!("{OUTSIDE}{url}"))) {
            continue;
        }
        let mut j = job(url);
        let old = stored(&j);
        if let Some(done) = earlier.remove(&j.key()) {
            j = done;
        } else if !s.allows(url) {
            links.push((url, "disallowed by robots.txt".to_owned()));
            continue;
        } else if refused.is_some() || asked >= budget || old && !weekly_turn(&j.key(), day) {
            match old {
                // Only the address. history.py keeps everything that is stored.
                true => jobs.push(j),
                false => links.push((url, "not read yet".to_owned())),
            }
            continue;
        } else {
            asked += 1;
            if let Err(x) = page(&s, &mut j).await {
                warn!(i = e.i, url, error = %format!("{x:#}"), "no job page");
                let status = x.downcast_ref::<Refused>().map(|r| r.status);
                // A closed job is gone or sends the visitor elsewhere. Any other refusal is meant for us.
                if status.is_some_and(|n| ![301, 302, 303, 307, 308, 404, 410].contains(&n)) {
                    refused = Some(format!("{x:#}; stopped after {read} job pages"));
                }
                links.push((url, format!("{x:#}")));
                continue;
            }
            read += 1;
            if let Some(s) = &saved {
                s.store(&j).await?;
            }
        }
        let unit = j.department.as_deref().unwrap_or("no unit named");
        if e.units.is_empty() || e.units.iter().any(|u| u == unit) {
            jobs.push(j);
        } else {
            links.push((url, format!("{OUTSIDE}{unit}")));
        }
    }
    if let Some(why) = refused.as_ref().filter(|_| read + restored == 0) {
        bail!("{why}");
    }
    info!(
        i = e.i,
        addresses = total,
        read,
        jobs = jobs.len(),
        refused,
        "sitemap"
    );
    Ok(
        json!({"i":e.i,"time":chrono::Utc::now().to_rfc3339(),"jobs":jobs,
        "board":{"declared_total":total,"pages":read,"partial":true,"links":links,"refused":refused}}),
    )
}

#[cfg(test)]
mod tests {
    use super::super::tests::{employer, status, Mock, FAST};
    use super::*;
    use std::sync::atomic::Ordering;

    // Captured on 14 December 2026 and shortened: OU's sitemap, two of its job pages,
    // and what MaineHealth answered instead of its robots.txt.
    const SITEMAP: &str = r#"<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://jobs.ou.edu/events</loc>
    <lastmod>2026-03-19</lastmod>
  </url>
  <url>
    <loc>https://jobs.ou.edu/jobs/peak-research-technician-oklahoma-city-oklahoma-united-states</loc>
    <lastmod>2026-04-24</lastmod>
  </url>
  <url>
    <loc>https://jobs.ou.edu/jobs/electric-design-engineer-norman-oklahoma-united-states</loc>
    <lastmod>2026-12-10</lastmod>
  </url>
  <url>
    <loc>https://jobs.ou.edu/jobs/education-program-coordinator-oklahoma-city-oklahoma-united-states-0aa719f7-4799-462f-89ad-eeb7c651e31a</loc>
    <lastmod>2026-11-27</lastmod>
  </url>
  <url>
    <loc>https://jobs.ou.edu/jobs/dental-surgical-assistant-oms-residency-oklahoma-city-oklahoma-united-states</loc>
    <lastmod>2026-12-10</lastmod>
  </url>
</urlset>"#;
    const MEDICINE: &str = r#"<script type="application/ld+json">{"@context":"https://schema.org/","@type":"JobPosting","title":"Education Program Coordinator","description":"<p><strong>Pay Range: </strong>Targeted salary of $50,300, depending on education and experience.</p>","datePosted":"2026-08-18T21:39:56Z","employmentType":"FULL_TIME","validThrough":"2027-03-14T16:59:28Z","hiringOrganization":{"@type":"Organization","name":"University of Oklahoma"},"identifier":{"@type":"PropertyValue","name":"University of Oklahoma","value":"a471d3ecc8b6ef400af02118c112071b"},"directApply":false,"jobLocation":[{"@type":"Place","address":{"@type":"PostalAddress","streetAddress":"","addressLocality":"Oklahoma City","addressRegion":"Oklahoma","addressCountry":"US"}}]}</script>
<div class="job-component-details job-component-details-a471d3ecc8b6ef400af02118c112071b">
    <div class="job-component-list">
    <ul>
          <li class="job-component-icon-and-text job-component-requisition-identifier">
    <i class="fas fa-passport" aria-hidden="true" aria-label="Requisition identifier" title="Requisition identifier"></i>
    <span>
      493832
</span></li>
</ul>  </div>
  <div class="job-component-list job-component-list-location">
  <ul>
        <li class="job-component-icon-and-text job-component-location">
    <i class="fas fa-location-arrow" aria-hidden="true" aria-label="Location" title="Location"></i>
    <span>
      Oklahoma City
</span></li>
  </ul>
</div>
  <div class="job-component-list job-component-list-category">
  <ul>
        <li class="job-component-icon-and-text job-component-category">
    <i class="fas fa-industry" aria-hidden="true" aria-label="Category" title="Category"></i>
    <span>
      Academic Programs/Instructional Support
</span></li>
  </ul>
</div>
    <div class="job-component-list">
    <ul>
          <li class="job-component-icon-and-text job-component-string-field-1">
    <i class="fas fa-asterisk" aria-hidden="true" aria-label="College/Office" title="College/Office"></i>
    <span>
      College of Medicine
</span></li>
          <li class="job-component-icon-and-text job-component-dropdown-field-1">
    <i class="fas fa-asterisk" aria-hidden="true" aria-label="Salary Grade" title="Salary Grade"></i>
    <span>
      S08
</span></li>
</ul>  </div>
</div></div>"#;
    const NORMAN: &str = r#"<script type="application/ld+json">{"@context":"https://schema.org/","@type":"JobPosting","title":"*Electric Design Engineer","description":"<p><strong>Pay Range: </strong>Commensurate based on experience</p>","datePosted":"2026-04-20T13:08:58Z","employmentType":"FULL_TIME","validThrough":"2027-03-14T17:24:44Z","hiringOrganization":{"@type":"Organization","name":"University of Oklahoma"},"identifier":{"@type":"PropertyValue","name":"University of Oklahoma","value":"5a722a070681a52baa136955e1e67c25"},"directApply":false,"jobLocation":[{"@type":"Place","address":{"@type":"PostalAddress","streetAddress":"","addressLocality":"Norman","addressRegion":"Oklahoma","addressCountry":"US"}}]}</script>
<div class="job-component-details job-component-details-5a722a070681a52baa136955e1e67c25">
    <div class="job-component-list">
    <ul>
          <li class="job-component-icon-and-text job-component-requisition-identifier">
    <i class="fas fa-passport" aria-hidden="true" aria-label="Requisition identifier" title="Requisition identifier"></i>
    <span>
      492646
</span></li>
</ul>  </div>
  <div class="job-component-list job-component-list-location">
  <ul>
        <li class="job-component-icon-and-text job-component-location">
    <i class="fas fa-location-arrow" aria-hidden="true" aria-label="Location" title="Location"></i>
    <span>
      Norman
</span></li>
  </ul>
</div>
  <div class="job-component-list job-component-list-category">
  <ul>
        <li class="job-component-icon-and-text job-component-category">
    <i class="fas fa-industry" aria-hidden="true" aria-label="Category" title="Category"></i>
    <span>
      Campus Operations/Safety
</span></li>
  </ul>
</div>
    <div class="job-component-list">
    <ul>
          <li class="job-component-icon-and-text job-component-string-field-1">
    <i class="fas fa-asterisk" aria-hidden="true" aria-label="College/Office" title="College/Office"></i>
    <span>
      Operations - NRM
</span></li>
          <li class="job-component-icon-and-text job-component-dropdown-field-1">
    <i class="fas fa-asterisk" aria-hidden="true" aria-label="Salary Grade" title="Salary Grade"></i>
    <span>
      S11
</span></li>
</ul>  </div>
</div></div>"#;
    const CHALLENGE: &str = r#"<!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title><script>window._cf_chl_opt = {</script>"#;
    const ROBOTS: &str = "# University of Oklahoma Robots Txt\n\nUser-agent: bedrockbot\nDisallow: /\n\nUser-agent: *\nDisallow: /v1/candidate_details\nDisallow: /me/\nDisallow: /api/\nDisallow: /pages/*/blocks/\nDisallow: /jobs/search?query=\nDisallow: /jobs/search?*&query=\n\nCrawl-delay: 5\n\nSitemap: https://jobs.ou.edu/sitemap.xml";
    const MAINE: &str = "https://www.careersatmainehealth.org";
    const JOBS: &str = "https://jobs.ou.edu/jobs/";
    const COORDINATOR: &str = "education-program-coordinator-oklahoma-city-oklahoma-united-states-0aa719f7-4799-462f-89ad-eeb7c651e31a";

    type Reply = Result<Response, TransportError>;
    fn html(body: &str) -> Reply {
        Ok(Response {
            status: 200,
            body: body.as_bytes().to_vec(),
            ..Response::default()
        })
    }
    async fn read(
        e: &Employer,
        replies: Vec<Reply>,
        known: &[String],
        budget: usize,
    ) -> (Result<Value>, usize) {
        let known = known.iter().map(|k| (e.i, k.clone())).collect();
        let (m, g) = (Mock::new(replies), gate(Duration::from_millis(1)));
        let r = collect(&m, e, &g, FAST, &known, budget, None).await;
        (r, m.calls.load(Ordering::SeqCst))
    }
    fn state<'a>(v: &'a Value, part: &str) -> &'a str {
        let links = v["board"]["links"].as_array().unwrap();
        let found = links.iter().find(|l| l[0].as_str().unwrap().contains(part));
        found.map_or("", |l| l[1].as_str().unwrap())
    }

    #[test]
    fn the_captured_sitemap_names_job_pages_newest_first() {
        let found = addresses(SITEMAP, &employer(1).sitemap).unwrap();
        assert_eq!(found.len(), 4, "/events is no job");
        assert_eq!(found[0].0, "2026-12-10");
        assert!(found[3].1.contains("/jobs/peak-research-technician"));
        for other in [
            "https://x.invalid/jobs/a",
            "https://jobs.ou.edu/jobs/search",
            "https://jobs.ou.edu/jobs/a?query=b",
        ] {
            let xml = format!("<urlset><url><loc>{other}</loc></url></urlset>");
            assert!(addresses(&xml, &employer(1).sitemap).unwrap().is_empty());
        }
    }
    #[test]
    fn the_captured_page_gives_number_unit_place_and_date() {
        let mut j = Job::default();
        parse(MEDICINE, &employer(1), &mut j).unwrap();
        assert_eq!(j.title, "Education Program Coordinator");
        assert_eq!(j.requisition.as_deref(), Some("493832"));
        assert_eq!(j.department.as_deref(), Some("College of Medicine"));
        assert_eq!(j.location.as_deref(), Some("Oklahoma City, Oklahoma, US"));
        assert_eq!(j.explicit_us, Some(true));
        let date = (
            "pageup.datePosted".to_owned(),
            "2026-08-18T21:39:56Z".to_owned(),
        );
        assert_eq!(j.dates, [date]);
        assert!(j.description.unwrap().contains("$50,300"));
        // A page without job data is an error, and a challenge is a refusal.
        let e = employer(1);
        let refused = |page| {
            parse(page, &e, &mut Job::default())
                .unwrap_err()
                .is::<Refused>()
        };
        assert!(!refused("<p>Closed</p>") && refused(CHALLENGE));
    }
    #[tokio::test]
    async fn other_units_are_links_and_the_first_challenge_ends_the_reading() {
        let gone = || status(404, &[]);
        let start = || vec![html(ROBOTS), html(SITEMAP)];
        let mut script = start();
        script.extend([html(NORMAN), gone(), html(MEDICINE), status(202, &[])]);
        let (r, calls) = read(&employer(1), script, &[], 200).await;
        let v = r.unwrap();
        assert_eq!((calls, v["jobs"].as_array().unwrap().len()), (6, 1));
        assert_eq!(v["jobs"][0]["requisition"], "493832");
        assert_eq!(
            state(&v, "electric-design"),
            "out of scope: Operations - NRM"
        );
        assert!(state(&v, "dental-surgical").contains("HTTP 404"));
        assert!(state(&v, "peak-research").contains("HTTP 202"));
        let why = v["board"]["refused"].as_str().unwrap();
        assert!(why.contains("HTTP 202") && why.contains("after 2 job pages"));
        assert_eq!(v["board"]["partial"], true);
        // No request follows the challenge, and nothing read at all is a failure.
        let mut script = start();
        script.extend([html(CHALLENGE), html(MEDICINE)]);
        let (r, calls) = read(&employer(1), script, &[], 200).await;
        assert!(format!("{:#}", r.unwrap_err()).contains("browser challenge"));
        assert_eq!(calls, 3);
    }
    #[tokio::test]
    async fn known_pages_are_not_read_again_and_the_budget_holds() {
        let day = chrono::Utc::now().timestamp() / 86_400;
        let url = format!("{JOBS}{COORDINATOR}");
        let outside =
            format!("{OUTSIDE}{JOBS}electric-design-engineer-norman-oklahoma-united-states");
        let script = vec![html(ROBOTS), html(SITEMAP), html(MEDICINE)];
        let (r, calls) = read(&employer(1), script, &[url.clone(), outside], 1).await;
        let v = r.unwrap();
        assert_eq!(calls, 3);
        assert_eq!(state(&v, "electric-design"), "");
        assert_eq!(state(&v, "peak-research"), "not read yet");
        let stub = &v["jobs"][1];
        assert_eq!((&stub["detail"], &stub["title"]), (&json!(url), &json!("")));
        assert!(weekly_turn(&url, day) || stub["description"].is_null());
    }
    #[tokio::test]
    async fn robots_txt_is_obeyed() {
        // Boise State: every address is disallowed, so not even the sitemap is requested.
        let rules = "User-agent: bedrockbot\nDisallow: /\n\nUser-agent: *\nDisallow: /\n\nCrawl-delay: 5\n\nSitemap: https://jobs.boisestate.edu/sitemap.xml";
        let mut e = employer(73);
        e.sitemap = "https://jobs.boisestate.edu/sitemap.xml".into();
        let (r, calls) = read(&e, vec![html(rules), html(SITEMAP)], &[], 9).await;
        assert!(format!("{:#}", r.unwrap_err()).contains("disallowed by robots.txt"));
        assert_eq!(calls, 1);
        // MaineHealth: robots.txt itself is refused.
        let mut e = employer(16);
        e.sitemap = format!("{MAINE}/sitemap.xml");
        let (r, calls) = read(&e, vec![status(403, &[]), html(SITEMAP)], &[], 9).await;
        assert!(format!("{:#}", r.unwrap_err()).contains("robots.txt HTTP 403"));
        assert_eq!(calls, 1);
        // One disallowed page is recorded and not requested.
        let rules = format!("{ROBOTS}\nDisallow: /jobs/electric");
        let script = vec![html(&rules), html(SITEMAP), html(MEDICINE)];
        let (r, calls) = read(&employer(1), script, &[], 1).await;
        assert_eq!(calls, 3);
        assert_eq!(state(&r.unwrap(), "electric"), "disallowed by robots.txt");
    }
    #[test]
    fn missing_job_numbers_are_reported() {
        // The address form of MaineHealth. The numbers are made up, its sitemap could not be read.
        let xml: String = [100_829, 100_828, 100_825, 100_823]
            .iter()
            .map(|n| format!("<url><loc>{MAINE}/jobs/{n}-nurse</loc></url>"))
            .collect();
        let found = addresses(&xml, &format!("{MAINE}/sitemap.xml")).unwrap();
        let ids = found.iter().filter_map(|(_, u)| number(u)).collect();
        assert_eq!(gaps(ids), [(100_826, 100_827), (100_824, 100_824)]);
        assert_eq!(number(&format!("{JOBS}{COORDINATOR}")), None);
        assert!(gaps(vec![7, 8, 9]).is_empty() && gaps(vec![]).is_empty());
    }
}
