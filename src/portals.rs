//! Full boards beyond Workday, Oracle and classic iCIMS. Each adapter reads what the
//! portal's own search page loads. `boards.rs` checks robots.txt and completeness.
use super::boards::{css, host, text, Listing, Session};
use super::*;
use scraper::{ElementRef, Html};

const TALEO_SEARCH: &str = r#"{"multilineEnabled":false,"sortingSelection":{"sortBySelectionParam":"3","ascendingSortingOrder":"false"},"fieldData":{"fields":{"KEYWORD":"","LOCATION":""},"valid":true},"filterSelectionParam":{"searchFilterSelections":[]},"advancedSearchFiltersSelectionParam":{"searchFilterSelections":[]}}"#;

/// Portals whose list is plain HTML: how to ask for the next page, find the jobs and read the total.
struct Markup {
    query: fn(&Listing) -> String,
    row: &'static str,
    link: &'static str,
    place: &'static str,
    total: (&'static str, &'static str),
}
fn markup(platform: &str) -> Option<Markup> {
    Some(match platform {
        "PageUp" => Markup {
            query: |l| format!("page={}", l.pages + 1),
            row: "article.job-search-results-card-col, tr",
            link: r#"a[id^="link_job_title"]"#,
            place: r#"[id^="location_"]"#,
            total: ("of ", " in total"),
        },
        "SAP SuccessFactors" => Markup {
            query: |l| {
                let n = l.jobs.len();
                format!("q=&sortColumn=referencedate&sortDirection=desc&startrow={n}")
            },
            row: "tr.data-row",
            link: "a.jobTitle-link",
            place: ".jobLocation",
            total: ("of ", " Page "),
        },
        "Avature" => Markup {
            query: |l| format!("jobRecordsPerPage=20&jobOffset={}", l.jobs.len()),
            // Two layouts whose list names a place, then any other layout.
            row: "article.article--result, li.listSingleColumnItem, h3, h4",
            link: r#"a[href*="/JobDetail/"]"#,
            place: ".list-item-country, .listSingleColumnItemMiscDataItem:nth-of-type(3)",
            total: ("of ", " results"),
        },
        "City of Hope site" => Markup {
            query: |l| format!("page_jobs={}", l.pages + 1),
            // Featured jobs sit outside this block and repeat on every page.
            row: ".search-results > div",
            link: r#"a[href^="/job/"]"#,
            place: ".details-list dd:nth-of-type(2)",
            total: ("Found ", " jobs at"),
        },
        "Trakstar Hire" => Markup {
            query: |_| String::new(),
            row: "body",
            link: r#"a[href*="/jobs/"]"#,
            place: "",
            total: ("", ""),
        },
        _ => return None,
    })
}
pub fn known(platform: &str) -> bool {
    markup(platform).is_some() || ["iCIMS Jibe", "Taleo", "BambooHR", "Phenom"].contains(&platform)
}

/// Text a visitor sees, without scripts and styles.
fn visible(doc: &Html) -> String {
    let words = doc.tree.nodes().filter(|n| {
        let parent = n.parent().and_then(|p| p.value().as_element());
        !parent.is_some_and(|e| ["script", "style"].contains(&e.name()))
    });
    let words = words.filter_map(|n| n.value().as_text().map(|t| t.to_string()));
    let s = words.collect::<Vec<_>>().join(" ");
    s.split_whitespace().collect::<Vec<_>>().join(" ")
}
/// SuccessFactors writes "City, State, Country, Postcode", where a country code is never left out.
/// "+2 more" hides the other places, so without a visible US place nothing is known about them.
fn country_code(place: &str) -> Option<bool> {
    let (shown, more) = match place.split_once(" +") {
        Some((shown, _)) => (shown, true),
        None => (place, false),
    };
    let code = |p: &&str| p.len() == 2 && p.bytes().all(|b| b.is_ascii_uppercase());
    let us = shown.split(", ").filter(code).last()? == "US";
    (us || !more).then_some(us)
}
/// The number in `{before}1,234{after}`.
fn number(text: &str, (before, after): (&str, &str)) -> Option<u64> {
    text.match_indices(after).find_map(|(end, _)| {
        let head = &text[..end];
        let start = head.trim_end_matches(|c: char| c.is_ascii_digit() || c == ',');
        let digits = head[start.len()..].replace(',', "");
        start.ends_with(before).then(|| digits.parse().ok())?
    })
}
fn html_page(body: &str, board: &str, m: &Markup) -> Result<(Option<u64>, Vec<Job>)> {
    let doc = Html::parse_document(body);
    let total = match m.total.1 {
        "" => None,
        _ => Some(number(&visible(&doc), m.total).context("job total missing")?),
    };
    let (base, link) = (Url::parse(board)?, css(m.link));
    let mut jobs = Vec::<Job>::new();
    for row in doc.select(&css(m.row)) {
        for a in row.select(&link) {
            let mut u = base.join(a.value().attr("href").unwrap_or(""))?;
            u.set_query(None);
            ensure!(u.host_str() == base.host_str(), "off-board job link {u}");
            let seg: Vec<&str> = u.path_segments().into_iter().flatten().collect();
            let seg: Vec<&str> = seg.into_iter().filter(|s| !s.is_empty()).collect();
            // City of Hope puts the job number second: /job/12520/title/.
            let id = if seg.first() == Some(&"job") && seg.len() == 3 && m.total.0 == "Found " {
                seg[1]
            } else {
                seg.last().copied().unwrap_or("")
            };
            let heading = a.select(&css("h3")).next().unwrap_or(a);
            let title = text(heading);
            // The same job is linked twice, for phones and for wide screens.
            if title.is_empty() || id == "jobs" || jobs.iter().any(|j| j.detail == u.as_str()) {
                continue;
            }
            let place = (!m.place.is_empty())
                .then(|| row.select(&css(m.place)).map(text).next())
                .flatten();
            jobs.push(Job {
                posting_id: id.to_owned(),
                id_source: Some("url".into()),
                title,
                detail: u.to_string(),
                location: place.filter(|p| !p.is_empty()),
                ..Job::default()
            });
        }
    }
    Ok((total, jobs))
}

/// Read all pages once. Servers of one portal can disagree by a job, so the highest stated total counts.
async fn read_once<T: Transport>(s: &Session<'_, T>, portal: &str) -> Result<Listing> {
    let mut one = Listing::default();
    let board = s.e.board.trim_end_matches('/').to_owned();
    let origin = format!("https://{}", host(&board).context("host")?);
    loop {
        let (n, page) = (one.jobs.len(), one.pages + 1);
        let (total, jobs) = match s.e.platform.as_str() {
            "iCIMS Jibe" => {
                let v = s
                    .json(&format!("{origin}/api/jobs?page={page}&limit=100"), None)
                    .await?;
                (v["totalCount"].as_u64(), jibe_page(&v, &board)?)
            }
            "Taleo" => {
                let mut body: Value = serde_json::from_str(TALEO_SEARCH)?;
                body["pageNo"] = json!(page);
                let v = s.json(&format!("{origin}/careersection/rest/jobboard/searchjobs?lang=en&portal={portal}"), Some(&body)).await?;
                (
                    v["pagingData"]["totalCount"].as_u64(),
                    taleo_page(&v, &board)?,
                )
            }
            "BambooHR" => {
                let v = s.json(&format!("{board}/list"), None).await?;
                (
                    v["meta"]["totalCount"].as_u64(),
                    bamboo_page(&v["result"], &board)?,
                )
            }
            "Phenom" => {
                let r = expect_ok(
                    s.fetch(
                        &format!("{board}?from={n}&s=1&rk=l-most-recent&sortBy=Most%20recent"),
                        None,
                    )
                    .await?,
                    s.e,
                )?;
                let v = embedded(
                    &String::from_utf8_lossy(&r.body),
                    "\"eagerLoadRefineSearch\":",
                )?;
                (
                    v["totalHits"].as_u64(),
                    phenom_page(&v["data"]["jobs"], &board)?,
                )
            }
            other => {
                let m = markup(other).context("no adapter for this platform")?;
                let mut u = Url::parse(&s.e.board)?;
                u.set_query(Some((m.query)(&one)).filter(|q| !q.is_empty()).as_deref());
                let r = expect_ok(s.fetch(u.as_str(), None).await?, s.e)?;
                let (total, mut jobs) =
                    html_page(&String::from_utf8_lossy(&r.body), &s.e.board, &m)?;
                if other == "SAP SuccessFactors" {
                    for j in &mut jobs {
                        j.explicit_us = country_code(j.location.as_deref().unwrap_or(""));
                    }
                }
                if total.is_none() {
                    one.add(jobs)?;
                    return Ok(one);
                }
                (total, jobs)
            }
        };
        let total = total.context("job total missing")?;
        ensure!(
            total <= boards::MAX_LISTED,
            "partial board: above {}",
            boards::MAX_LISTED
        );
        let total = total.max(one.total.unwrap_or(0));
        one.total = Some(total);
        one.pages += 1;
        ensure!(
            jobs.is_empty() == (total == 0) || one.pages > 1,
            "the first page is empty or disagrees with a total of {total}"
        );
        let last = jobs.is_empty();
        one.jobs.extend(jobs);
        if last || one.jobs.len() as u64 >= total {
            return Ok(one);
        }
    }
}
/// Some portals shuffle jobs between pages, so that one pass repeats some and misses others.
/// Passes are added up until the number of different jobs equals the stated total.
pub async fn list<T: Transport>(s: &Session<'_, T>) -> Result<Listing> {
    let mut portal = String::new();
    if s.e.platform == "Taleo" {
        let page = expect_ok(s.fetch(&s.e.board, None).await?, s.e)?;
        let page = String::from_utf8_lossy(&page.body).into_owned();
        portal = page
            .split("portal=")
            .skip(1)
            .map(|x| x.chars().take_while(char::is_ascii_digit).collect())
            .find(|x: &String| x.len() > 5)
            .context("Taleo portal number")?;
    }
    let partial = s.e.status == PARTIAL;
    let (mut all, mut seen) = (Listing::default(), HashSet::new());
    for _ in 0..if partial { 1 } else { 8 } {
        let one = read_once(s, &portal).await?;
        (all.total, all.pages) = (all.total.max(one.total), all.pages + one.pages);
        let mut pass = HashSet::new();
        for j in one.jobs {
            let mut key = j.key();
            while j.anonymous() && !pass.insert(key.clone()) {
                key.push('+');
            }
            if seen.insert(key) {
                all.jobs.push(j);
            }
        }
        if all.total.is_none_or(|n| all.jobs.len() as u64 >= n) {
            break;
        }
    }
    all.partial = partial;
    all.finish()
}
fn items<'a>(v: &'a Value, what: &'static str) -> Result<&'a Vec<Value>> {
    v.as_array().context(what)
}
/// The page of a job, or nothing when it has no identifier that can safely go into an address.
pub fn address(id: &str, url: impl Fn(&str) -> String) -> String {
    let fine = |c: char| c.is_ascii_alphanumeric() || "-_.".contains(c);
    if id.is_empty() || id.contains("..") || !id.chars().all(fine) {
        return String::new();
    }
    url(id)
}
fn join(parts: impl IntoIterator<Item = Value>) -> Option<String> {
    let parts: Vec<String> = parts.into_iter().map(|v| val(&v)).collect();
    let parts: Vec<String> = parts.into_iter().filter(|s| !s.is_empty()).collect();
    (!parts.is_empty()).then(|| parts.join(", "))
}
fn date(field: &str, v: &Value) -> Vec<(String, String)> {
    opt(v)
        .filter(|s| !s.is_empty())
        .map(|s| (field.to_owned(), s))
        .into_iter()
        .collect()
}

fn jibe_page(v: &Value, board: &str) -> Result<Vec<Job>> {
    let page = items(&v["jobs"], "jobs")?.iter().map(|j| {
        let j = &j["data"];
        let id = id_of(&j["slug"]);
        let mut description = val(&j["description"]);
        for (name, key) in [
            ("Responsibilities", "responsibilities"),
            ("Qualifications", "qualifications"),
        ] {
            let part = val(&j[key]);
            if !part.is_empty() && !description.contains(&part) {
                description += &format!("\n<h3>{name}</h3>\n{part}");
            }
        }
        Ok(Job {
            title: val(&j["title"]),
            location: join([j["full_location"].clone(), j["country"].clone()]),
            explicit_us: opt(&j["country_code"]).map(|c| c == "US"),
            requisition: opt(&j["req_id"]),
            description: Some(description),
            detail: address(&id, |id| format!("{board}/{id}?lang=en-us")),
            apply: opt(&j["apply_url"]),
            employment_type: opt(&j["employment_type"]),
            entity: opt(&j["hiring_organization"]),
            dates: date("jibe.posted_date", &j["posted_date"]),
            posting_id: id,
            ..Job::default()
        })
    });
    page.collect()
}
/// Column order differs per employer. The title is first and the date is the one that looks like a date.
fn taleo_page(v: &Value, board: &str) -> Result<Vec<Job>> {
    let base = board.strip_suffix("jobsearch.ftl").context("Taleo board")?;
    let page = items(&v["requisitionList"], "requisitionList")?
        .iter()
        .map(|j| {
            let id = id_of(&j["contestNo"]);
            let column = items(&j["column"], "column")?;
            let posted = column.iter().skip(1).find(|c| {
                let c = c.as_str().unwrap_or("");
                chrono::NaiveDate::parse_from_str(c, "%b %d, %Y").is_ok()
            });
            let place = j["locationsColumns"][0]
                .as_u64()
                .and_then(|n| column.get(n as usize))
                .and_then(|c| serde_json::from_str::<Vec<String>>(c.as_str()?).ok());
            Ok(Job {
                title: val(column.first().context("title")?),
                location: place.map(|p| p.join("; ")),
                requisition: Some(id.clone()).filter(|id| !id.is_empty()),
                detail: address(&id, |id| format!("{base}jobdetail.ftl?job={id}&lang=en")),
                dates: posted.map_or(vec![], |d| date("taleo.PostingDate", d)),
                posting_id: id,
                ..Job::default()
            })
        });
    page.collect()
}
fn bamboo_page(v: &Value, board: &str) -> Result<Vec<Job>> {
    let page = items(v, "result")?.iter().map(|j| {
        let id = id_of(&j["id"]);
        Ok(Job {
            title: val(&j["jobOpeningName"]),
            detail: address(&id, |id| format!("{board}/{id}")),
            department: opt(&j["departmentLabel"]),
            employment_type: opt(&j["employmentStatusLabel"]),
            posting_id: id,
            ..Job::default()
        })
    });
    page.collect()
}
fn phenom_page(v: &Value, board: &str) -> Result<Vec<Job>> {
    let base = board
        .strip_suffix("search-results")
        .context("Phenom board")?;
    let page = items(v, "jobs")?.iter().map(|j| {
        let id = id_of(&j["jobId"]);
        let places = j["multi_location"].as_array().into_iter().flatten();
        let places: Vec<String> = places.map(val).collect();
        Ok(Job {
            title: val(&j["title"]),
            location: Some(if places.is_empty() {
                val(&j["location"])
            } else {
                places.join("; ")
            }),
            explicit_us: opt(&j["country"]).map(|c| c == "United States"),
            requisition: opt(&j["reqId"]),
            detail: address(&id, |id| format!("{base}job/{id}")),
            department: opt(&j["department"]),
            employment_type: opt(&j["type"]),
            dates: date("phenom.postedDate", &j["postedDate"]),
            posting_id: id,
            ..Job::default()
        })
    });
    page.collect()
}
/// The JSON value that follows `marker` inside a page script.
fn embedded(html: &str, marker: &str) -> Result<Value> {
    let (_, rest) = html.split_once(marker).context("page data missing")?;
    serde_json::Deserializer::from_str(rest)
        .into_iter::<Value>()
        .next()
        .context("page data missing")?
        .context("page data")
}

// ---------------------------------------------------------------- details

pub async fn detail<T: Transport>(s: &Session<'_, T>, j: &mut Job) -> Result<()> {
    if s.e.platform == "BambooHR" {
        let v = s.json(&format!("{}/detail", j.detail), None).await?;
        let v = &v["result"]["jobOpening"];
        j.description = Some(opt(&v["description"]).context("description")?);
        let l = &v["location"];
        j.location = join([
            l["city"].clone(),
            l["state"].clone(),
            l["addressCountry"].clone(),
        ]);
        j.explicit_us = opt(&l["addressCountry"]).map(|c| c == "United States");
        j.dates = date("bamboohr.datePosted", &v["datePosted"]);
        return Ok(());
    }
    let body = expect_ok(s.fetch(&j.detail, None).await?, s.e)?.body;
    let html = String::from_utf8_lossy(&body);
    match s.e.platform.as_str() {
        "Taleo" => {
            j.description = Some(taleo_description(&html)?);
            Ok(())
        }
        "SAP SuccessFactors" => successfactors_detail(&html, j),
        "Avature" => avature_detail(&html, j),
        // Phenom prints the current date as datePosted, so only the list date is kept.
        "Phenom" => json_ld(&html, "", j).map(drop),
        "PageUp" => json_ld(&html, "pageup.datePosted", j).map(drop),
        "City of Hope site" => json_ld(&html, "cityofhope.datePosted", j).map(drop),
        _ => json_ld(&html, "trakstar.datePosted", j).map(drop),
    }
}
/// Read the schema.org JobPosting block that a page publishes for search engines.
pub fn json_ld(html: &str, date_field: &str, j: &mut Job) -> Result<Value> {
    let doc = Html::parse_document(html);
    let v = doc
        .select(&css(r#"script[type="application/ld+json"]"#))
        .filter_map(|s| {
            // Some portals leave raw line breaks inside strings.
            let raw = s.text().collect::<String>().replace(char::is_control, " ");
            serde_json::from_str::<Value>(&raw).ok()
        })
        .find(|v| v["@type"] == "JobPosting")
        .context("no JobPosting data")?;
    let mut description = v["description"].as_str().context("description")?.to_owned();
    if !description.contains('<') && description.contains("&lt;") {
        description = html_escape::decode_html_entities(&description).into_owned();
    }
    j.description = Some(description);
    let many = |x: &Value| match x {
        Value::Array(a) => a.clone(),
        Value::Null => vec![],
        one => vec![one.clone()],
    };
    let places: Vec<Value> = many(&v["jobLocation"])
        .iter()
        .map(|l| l["address"].clone())
        .collect();
    let name = |a: &Value| {
        let parts = ["addressLocality", "addressRegion", "addressCountry"].map(|k| a[k].clone());
        join(
            parts
                .into_iter()
                .filter(|x| x != "UNAVAILABLE" && x != "None"),
        )
    };
    if !places.is_empty() {
        j.location = Some(
            places
                .iter()
                .filter_map(name)
                .collect::<Vec<_>>()
                .join("; "),
        );
        let us = |a: &Value| {
            ["US", "USA", "United States"].contains(&a["addressCountry"].as_str().unwrap_or(""))
        };
        j.explicit_us = places
            .iter()
            .any(|a| a["addressCountry"].as_str().is_some_and(|c| c != "None"))
            .then(|| places.iter().any(us));
    }
    if let Some(kind) = join(many(&v["employmentType"])) {
        j.employment_type = Some(kind);
    }
    j.entity = opt(&v["hiringOrganization"]["name"]).or_else(|| opt(&v["hiringOrganization"]));
    if !date_field.is_empty() {
        j.dates = date(date_field, &v["datePosted"]);
    }
    Ok(v)
}
/// Taleo sends the job as one list of quoted strings. Rich text starts with `!*!`, percent-encoded.
fn taleo_description(html: &str) -> Result<String> {
    let (_, rest) = html
        .split_once("api.fillList('requisitionDescriptionInterface', 'descRequisition', [")
        .context("Taleo job data")?;
    let mut parts = Vec::<String>::new();
    for raw in rest.split("])").next().unwrap_or("").split("','") {
        if let Some(x) = raw.trim_matches('\'').strip_prefix("!*!") {
            let x = percent_decode(&x.replace("\\'", "'"));
            if !x.trim().is_empty() && !parts.contains(&x) {
                parts.push(x);
            }
        }
    }
    ensure!(!parts.is_empty(), "Taleo description missing");
    Ok(parts.join("\n"))
}
fn percent_decode(s: &str) -> String {
    let (b, mut out, mut i) = (s.as_bytes(), Vec::new(), 0);
    while i < b.len() {
        let hex = (b[i] == b'%').then(|| b.get(i + 1..i + 3)).flatten();
        let byte = hex
            .and_then(|h| std::str::from_utf8(h).ok())
            .and_then(|h| u8::from_str_radix(h, 16).ok());
        out.push(byte.unwrap_or(b[i]));
        i += if byte.is_some() { 3 } else { 1 };
    }
    String::from_utf8_lossy(&out).into_owned()
}
fn successfactors_detail(html: &str, j: &mut Job) -> Result<()> {
    let doc = Html::parse_document(html);
    let content = |name: &str| -> Vec<String> {
        doc.select(&css(&format!(r#"[itemprop="{name}"][content]"#)))
            .filter_map(|e| e.value().attr("content").map(str::to_owned))
            .collect()
    };
    let body = doc.select(&css(r#"[itemprop="description"]"#)).next();
    j.description = Some(body.context("description")?.inner_html());
    let countries = content("addressCountry");
    j.explicit_us = (!countries.is_empty()).then(|| countries.iter().any(|c| c == "US"));
    j.entity = content("hiringOrganization").pop();
    j.dates = content("datePosted")
        .into_iter()
        .take(1)
        .map(|d| ("successfactors.datePosted".to_owned(), d))
        .collect();
    Ok(())
}
/// Avature pages are laid out per employer, as pairs of a label and a value.
fn avature_detail(html: &str, j: &mut Job) -> Result<()> {
    let doc = Html::parse_document(html);
    let main = doc
        .select(&css("main, .mainContent, .main"))
        .next()
        .context("job text")?;
    let body = main.inner_html();
    ensure!(text(main).len() > 300, "job text missing");
    let field = |name: &str| {
        doc.select(&css(
            ".article__content__view__field__label, .fieldSetLabel",
        ))
        .find(|l| {
            text(*l)
                .trim_end_matches(':')
                .trim()
                .eq_ignore_ascii_case(name)
        })
        .and_then(|l| l.next_siblings().find_map(ElementRef::wrap))
        .map(text)
        .filter(|v| !v.is_empty())
    };
    if let (Some(city), Some(state)) = (field("City"), field("State")) {
        j.location = Some(format!("{city}, {state}"));
    }
    j.entity = field("Entity");
    j.requisition = field("Requisition Number");
    j.dates = field("Date Posted")
        .map(|d| ("avature.DatePosted".to_owned(), d))
        .into_iter()
        .collect();
    j.description = Some(body);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::super::tests::{employer, ok, status, Mock, FAST};
    use super::*;

    type Reply = Result<Response, TransportError>;
    fn html(body: &str) -> Reply {
        Ok(Response {
            status: 200,
            body: body.as_bytes().to_vec(),
            ..Response::default()
        })
    }
    /// Run one employer against scripted replies. robots.txt is always absent.
    async fn read(i: i64, replies: Vec<Reply>) -> Result<Vec<Value>> {
        let mut script = vec![status(404, &[])];
        script.extend(replies);
        let (m, g, none) = (
            Mock::new(script),
            gate(Duration::from_millis(1)),
            HashSet::new(),
        );
        let v = boards::collect(&m, &employer(i), &g, FAST, &none, 200, None).await?;
        Ok(v["jobs"].as_array().unwrap().clone())
    }
    fn error(r: Result<Vec<Value>>) -> String {
        format!("{:#}", r.unwrap_err())
    }
    const LD: &str = r#"<script type="application/ld+json">{"@type":"JobPosting","description":"&lt;p&gt;D&lt;/p&gt;",
"datePosted":"2026-12-13","employmentType":["FULL_TIME"],"hiringOrganization":{"name":"Org"},
"jobLocation":{"address":{"addressLocality":"Duarte","addressRegion":"CA","addressCountry":"US"}}}</script>"#;

    #[test]
    fn country_codes_and_missing_countries() {
        for (place, us) in [
            ("Skokie, IL, US, 60076", Some(true)),
            ("Rajpura, PB, IN, 140401", Some(false)),
            ("PL, 80-309", Some(false)),
            ("Skokie, IL, US +1 more…", Some(true)),
            ("MX +1 more…", None),
            ("", None),
        ] {
            assert_eq!(country_code(place), us, "{place}");
        }
        // Trakstar prints Python's "None" for an address it does not have.
        let page = LD.replace(r#""US""#, r#""None""#);
        let mut j = Job::default();
        json_ld(&page, "", &mut j).unwrap();
        assert_eq!(
            (j.explicit_us, j.location.as_deref()),
            (None, Some("Duarte, CA"))
        );
    }
    #[test]
    fn totals_are_read_from_visible_text_only() {
        let of = ("of ", " results");
        assert_eq!(number("1-20 of 1,749 results", of), Some(1749));
        assert_eq!(number("0 results found, 1-9 of 9 results", of), Some(9));
        assert_eq!(number("no results", of), None);
        let doc =
            Html::parse_document("<script>x = 'of 5 results'</script><p>1 of <b>7</b> results</p>");
        assert_eq!(number(&visible(&doc), of), Some(7));
    }
    #[test]
    fn lists_name_the_place_where_the_portal_shows_one() {
        for (i, row, place) in [
            (
                0,
                r#"<article class="article article--result"><h3><a href="/careers/JobDetail/A/1">A</a></h3>
<span class="list-item-country">United States</span></article>1-1 of 1 results"#,
                "United States",
            ),
            (
                82,
                r#"<li class="listSingleColumnItem"><h4><a href="/jobs/JobDetail/A/1">A</a></h4><p><span class="listSingleColumnItemMiscDataItem">Office</span>
<span class="listSingleColumnItemMiscDataItem">Number: 1</span><span class="listSingleColumnItemMiscDataItem">Boulder,
 Colorado</span></p></li>1-1 of 1 results"#,
                "Boulder, Colorado",
            ),
            (
                64,
                r#"Found 1 jobs at City of Hope<div class="search-results"><div><a href="/job/1/a/"><h3>A</h3></a><dl class="details-list">
<dt>Job Ref: </dt><dd>JR-1</dd><dt>Location: </dt><dd>Zion,  IL 60099 <i>(This is a remote job)</i></dd></dl></div></div>"#,
                "Zion, IL 60099 (This is a remote job)",
            ),
        ] {
            let e = employer(i);
            let (_, jobs) = html_page(row, &e.board, &markup(&e.platform).unwrap()).unwrap();
            assert_eq!((jobs.len(), jobs[0].location.as_deref()), (1, Some(place)));
        }
    }
    #[tokio::test]
    async fn jibe_carries_descriptions_in_the_list() {
        let job = |id: &str, country: &str| {
            json!({"data":{"slug":id,"title":"T","description":"About","qualifications":"Degree","full_location":"Queens, New York",
            "country":"United States","country_code":country,"req_id":id,"posted_date":"2026-12-12T20:48:00+0000","hiring_organization":"VNS Health"}})
        };
        let page = |jobs: Vec<Value>| ok(&json!({"totalCount":2,"jobs":jobs}));
        let jobs = read(
            22,
            vec![page(vec![job("1", "US")]), page(vec![job("2", "CA")])],
        )
        .await
        .unwrap();
        assert_eq!(
            jobs[0]["description"],
            "About\n<h3>Qualifications</h3>\nDegree"
        );
        assert_eq!(
            jobs[0]["dates"],
            json!([["jibe.posted_date", "2026-12-12T20:48:00+0000"]])
        );
        assert_eq!(
            (&jobs[0]["explicit_us"], &jobs[1]["explicit_us"]),
            (&json!(true), &json!(false))
        );
        // A portal that states zero jobs has an empty board. A silent one has failed.
        let none = read(71, vec![ok(&json!({"totalCount":0,"jobs":[]}))]).await;
        assert!(none.unwrap().is_empty());
        assert!(error(read(22, vec![page(vec![])]).await).contains("is empty"));
        // An unsafe or missing number gives no address to visit, and the job is kept.
        let odd = read(22, vec![page(vec![job("../x", "US"), job("", "US")])]).await;
        let odd = odd.unwrap();
        assert_eq!(
            (&odd[0]["detail"], &odd[1]["posting_id"]),
            (&json!(""), &json!(""))
        );
        // Two equal openings without any number are two jobs.
        let twins = read(22, vec![page(vec![job("", "US"), job("", "US")])]).await;
        assert_eq!(twins.unwrap().len(), 2);
    }
    #[tokio::test]
    async fn taleo_columns_and_encoded_description() {
        let list = ok(
            &json!({"pagingData":{"totalCount":1},"requisitionList":[{"contestNo":"P1","locationsColumns":[1],
            "column":["Teacher","[\"Dallas-Gill Elementary\"]","Dec 11, 2026"]}]}),
        );
        let detail = html("api.fillList('requisitionDescriptionInterface', 'descRequisition', ['1','Teacher','!*!%3Cp%3ETeach%27s 100%25%3C/p%3E','!*!%3Cp%3ETeach%27s 100%25%3C/p%3E','Dec 11, 2026']);");
        let start = || html("<a href='x?portal=8116760768'>");
        let jobs = read(70, vec![start(), list, detail]).await.unwrap();
        assert_eq!(jobs[0]["description"], "<p>Teach's 100%</p>");
        assert_eq!(jobs[0]["location"], "Dallas-Gill Elementary");
        assert_eq!(
            jobs[0]["dates"],
            json!([["taleo.PostingDate", "Dec 11, 2026"]])
        );
        assert!(jobs[0]["detail"]
            .as_str()
            .unwrap()
            .ends_with("/ext/jobdetail.ftl?job=P1&lang=en"));
        assert!(error(read(70, vec![html("maintenance")]).await).contains("portal number"));
    }
    #[tokio::test]
    async fn a_partial_employer_is_stored_as_a_partial_list() {
        let page = |ids: &[&str]| {
            let rows: Vec<Value> = ids
                .iter()
                .map(|id| json!({"contestNo":id,"locationsColumns":[1],"column":["T","[\"Hall\"]","Dec 11, 2026"]}))
                .collect();
            ok(&json!({"pagingData":{"totalCount":3},"requisitionList":rows}))
        };
        let detail = || {
            html("api.fillList('requisitionDescriptionInterface', 'descRequisition', ['!*!%3Cp%3Ex%3C/p%3E']);")
        };
        let script = || {
            let start = vec![status(404, &[]), html("portal=8116760768")];
            let pages = vec![page(&["P1"]), page(&["P2"]), page(&[]), detail(), detail()];
            Mock::new(start.into_iter().chain(pages).collect())
        };
        let (g, none) = (gate(Duration::from_millis(1)), HashSet::new());
        let mut e = employer(60);
        let v = boards::collect(&script(), &e, &g, FAST, &none, 200, None).await;
        let v = v.unwrap();
        assert_eq!(
            v["board"],
            json!({"declared_total":3,"pages":3,"partial":true})
        );
        assert_eq!(v["jobs"].as_array().unwrap().len(), 2);
        // The same answers are an error for an employer whose whole board is expected.
        e.status = FULL.into();
        let mut replies = vec![status(404, &[]), html("portal=8116760768")];
        replies.extend((0..8).flat_map(|_| [page(&["P1"]), page(&["P2"]), page(&[])]));
        let r = boards::collect(&Mock::new(replies), &e, &g, FAST, &none, 200, None).await;
        assert!(format!("{:#}", r.unwrap_err()).contains("partial board: 2 of 3"));
    }
    #[tokio::test]
    async fn successfactors_list_and_microdata() {
        let row = |id: u32| {
            format!(
                r#"<tr class="data-row"><td><span><a class="jobTitle-link" href="/job/Skokie-X/{id}/">Analyst</a></span>
<div><a class="jobTitle-link" href="/job/Skokie-X/{id}/">Analyst</a></div><span class="jobLocation">Skokie, IL, US, 60076</span></td></tr>"#
            )
        };
        let page = |id| {
            html(&format!("<span>Results <b>1 – 1</b> of <b>2</b></span><span>Page 1 of 2</span><table>{}</table>", row(id)))
        };
        let detail = || {
            html(
                r#"<meta itemprop="addressCountry" content="BE"><meta itemprop="addressCountry" content="US">
<meta itemprop="datePosted" content="Sat Dec 12 08:00:00 UTC 2026"><meta itemprop="hiringOrganization" content="DRiV"><div itemprop="description"><p>Do</p></div>"#,
            )
        };
        // Employer 4 has no hold, so descriptions are read.
        let jobs = read(4, vec![page(1), page(2), detail(), detail()])
            .await
            .unwrap();
        assert_eq!(jobs.len(), 2);
        assert_eq!(
            (
                &jobs[0]["title"],
                &jobs[0]["location"],
                &jobs[0]["explicit_us"]
            ),
            (
                &json!("Analyst"),
                &json!("Skokie, IL, US, 60076"),
                &json!(true)
            )
        );
        assert_eq!(jobs[0]["description"], "<p>Do</p>");
        assert_eq!(jobs[0]["dates"][0][0], "successfactors.datePosted");
        // A portal that shuffles its pages needs a second pass. One that never shows a job is partial.
        let shuffled = vec![page(1), page(1), page(2), page(2), detail(), detail()];
        assert_eq!(read(4, shuffled).await.unwrap().len(), 2);
        // The same rows every time still hide the second job.
        let stuck = (0..16).map(|_| page(1)).collect();
        assert!(error(read(4, stuck).await).contains("partial board: 1 of 2"));
    }
    #[tokio::test]
    async fn html_boards_with_structured_details() {
        let pageup = html(
            r#"<article class="job-search-results-card-col"><h3><a id="link_job_title_1" href="https://jobs.ou.edu/jobs/lab-tech">Lab Tech</a></h3></article>
<p>Displaying 1 - 1 of 1 in total</p>"#,
        );
        let jobs = read(1, vec![pageup, html(LD)]).await.unwrap();
        assert_eq!(
            (
                &jobs[0]["posting_id"],
                &jobs[0]["description"],
                &jobs[0]["location"]
            ),
            (
                &json!("lab-tech"),
                &json!("<p>D</p>"),
                &json!("Duarte, CA, US")
            )
        );
        assert_eq!(
            jobs[0]["dates"],
            json!([["pageup.datePosted", "2026-12-13"]])
        );
        // Featured jobs outside the result block are ignored.
        let hope = html(
            r#"<p>Found 1 jobs at City of Hope</p><a href="/job/9/featured/">Featured</a>
<div class="search-results"><div><a href="/job/12/nurse/"><h3>Nurse</h3></a><a href="/job/12/nurse/">Learn More</a></div></div>"#,
        );
        let jobs = read(64, vec![hope, html(LD)]).await.unwrap();
        assert_eq!(
            (jobs.len(), &jobs[0]["posting_id"], &jobs[0]["entity"]),
            (1, &json!("12"), &json!("Org"))
        );
        let filler = "duty ".repeat(80);
        let avature = html(
            r#"<h3><a href="https://careers.unifiservice.com/careers/JobDetail/Agent/15860">Agent</a></h3><div>1-1 of 1 results</div>"#,
        );
        let field = |l: &str, v: &str| {
            format!(
                r#"<div><div class="article__content__view__field__label">{l}</div><div>{v}</div></div>"#
            )
        };
        let detail = html(&format!(
            "<main>{filler}{}{}{}</main>",
            field("City", "Oakland"),
            field("State", "California"),
            field("Date", "Friday, December 25, 2026")
        ));
        let jobs = read(0, vec![avature, detail]).await.unwrap();
        assert_eq!(jobs[0]["location"], "Oakland, California");
        assert_eq!(
            jobs[0]["dates"],
            json!([]),
            "an unexplained date is no posting date"
        );
        // Trakstar states no total: one page is all there is.
        let jobs = read(
            33,
            vec![html(r#"<a href="/jobs/fk0/">Fellow</a>"#), html(LD)],
        )
        .await
        .unwrap();
        assert_eq!(jobs.len(), 1);
        assert!(
            error(read(1, vec![html("<p>Verify you are human</p>")]).await)
                .contains("total missing")
        );
        let foreign = html(
            r#"<table><tr><td><a id="link_job_title_1" href="https://x.invalid/jobs/a">A</a></td></tr></table><p>of 1 in total</p>"#,
        );
        assert!(error(read(1, vec![foreign]).await).contains("off-board"));
    }
    #[tokio::test]
    async fn json_boards_with_details() {
        let list = ok(
            &json!({"meta":{"totalCount":1},"result":[{"id":"98","jobOpeningName":"Analyst","employmentStatusLabel":"Full-Time"}]}),
        );
        let detail = ok(
            &json!({"result":{"jobOpening":{"description":"<p>x</p>","datePosted":"2026-10-30",
            "location":{"city":"Dallas","state":"Texas","addressCountry":"United States"}}}}),
        );
        // Employer 26 is held without known hiring entities, so only its list is read.
        let jobs = read(26, vec![list]).await.unwrap();
        assert!(jobs[0]["description"].is_null());
        let mut j = Job {
            detail: jobs[0]["detail"].as_str().unwrap().into(),
            ..Job::default()
        };
        let (m, g, e) = (
            Mock::new(vec![status(404, &[]), detail]),
            gate(Duration::from_millis(1)),
            employer(26),
        );
        let s = Session::open(&m, &e, &g, FAST).await.unwrap();
        super::detail(&s, &mut j).await.unwrap();
        assert_eq!(
            (j.location.as_deref(), j.explicit_us),
            (Some("Dallas, Texas, United States"), Some(true))
        );
    }
    #[test]
    fn phenom_keeps_the_list_date_and_not_the_page_date() {
        let page = r#"{"eagerLoadRefineSearch":{"totalHits":1,"data":{"jobs":[{"jobId":"12905","title":"T","country":"United States",
            "multi_location":["Mt Laurel, New Jersey, United States"],"postedDate":"2026-10-02T00:00:00.000+0000"}]}},"x":1}"#;
        let v = embedded(page, "\"eagerLoadRefineSearch\":").unwrap();
        let mut jobs = phenom_page(
            &v["data"]["jobs"],
            "https://careers.honda.com/us/en/search-results",
        )
        .unwrap();
        assert_eq!(jobs[0].detail, "https://careers.honda.com/us/en/job/12905");
        json_ld(LD, "", &mut jobs[0]).unwrap();
        assert_eq!(
            jobs[0].dates,
            [(
                "phenom.postedDate".to_owned(),
                "2026-10-02T00:00:00.000+0000".to_owned()
            )]
        );
    }
}
