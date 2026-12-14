//! Pilot collector. Reads the two allowlisted public feeds, with `--boards` every full
//! board in employers.json, and with `--browser` the remaining detail probes
//! through `browser.py`. Checkpoints each employer batch in SQLite and hands it to
//! `history.py stdin`.
mod boards;
mod portals;
mod sitemap;
use anyhow::{bail, ensure, Context, Result};
use futures::{stream, StreamExt};
use governor::{DefaultDirectRateLimiter, Quota, RateLimiter};
use reqwest::{Client, Url};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sqlx::SqlitePool;
use std::{
    collections::{BTreeMap, HashMap, HashSet},
    env, fmt,
    future::Future,
    process::{Output, Stdio},
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
    time::Duration,
};
use tokio::{
    io::AsyncWriteExt,
    process::{Child, Command},
    time::{sleep, timeout},
};
use tracing::{error, info, warn};

/// Hard cap on a decoded feed body. The legacy research script used the same 25 MB cap.
const MAX_BODY_BYTES: usize = 25 * 1024 * 1024;
/// Exit status used by `history.py stdin` when it rejects a snapshot as invalid.
const HISTORY_REJECTED: i32 = 3;
const HISTORY_LIMIT: Duration = Duration::from_secs(120);
const BROWSER_LIMIT: Duration = Duration::from_secs(300);
/// The employer list this program was built with. The file on disk must match it.
const PILOT: &str = include_str!("../employers.json");
const FULL: &str = "Full board supported";
const PARTIAL: &str = "Partial retrieval supported";

#[derive(Deserialize, Clone)]
struct Employer {
    i: i64,
    platform: String,
    feed: String,
    sample: String,
    board: String,
    review: String,
    seconds: u64,
    status: String,
    #[serde(default)]
    entities: HashMap<String, String>,
    /// Read the job pages named here instead of the job search.
    #[serde(default)]
    sitemap: String,
    /// Units whose jobs belong to this employer, on a portal shared with others. Empty means all.
    #[serde(default)]
    units: Vec<String>,
}
impl Employer {
    /// The shared part of the host name, such as myworkdayjobs.com. Platforms limit
    /// requests across all their customers, so these employers share one rate gate.
    fn domain(&self) -> Result<String> {
        let urls = [&self.feed, &self.board, &self.sample];
        let u = Url::parse(urls.into_iter().find(|u| !u.is_empty()).context("no URL")?)?;
        ensure!(u.scheme() == "https");
        let host = u.host_str().context("host")?.to_lowercase();
        let mut labels: Vec<&str> = host.rsplit('.').take(2).collect();
        labels.reverse();
        Ok(labels.join("."))
    }
}
#[derive(Serialize, Deserialize, Debug, Default)]
struct Job {
    /// The employer's number for this posting, empty when the source shows none.
    /// `identity.py` then derives an internal identifier. A job is never dropped for it.
    posting_id: String,
    /// "url" when the number was read from the job address and not from an identifier field.
    id_source: Option<String>,
    department: Option<String>,
    title: String,
    company: Option<String>,
    location: Option<String>,
    explicit_us: Option<bool>,
    requisition: Option<String>,
    description: Option<String>,
    detail: String,
    apply: Option<String>,
    first_published: Option<String>,
    updated: Option<String>,
    date_label: Option<String>,
    employment_type: Option<String>,
    work_arrangement: Option<String>,
    /// The company that the posting itself names as employer.
    entity: Option<String>,
    /// Raw source dates as (field, value). `rules.py` decides what each one proves.
    dates: Vec<(String, String)>,
}
/// The address without tracking parameters, so that one job has one address.
fn clean_url(url: &str) -> String {
    let Ok(mut u) = Url::parse(url) else {
        return url.to_owned();
    };
    let tracking = |k: &str| {
        let k = k.to_lowercase();
        k.starts_with("utm_")
            || [
                "gclid", "fbclid", "msclkid", "src", "source", "ref", "gh_src", "iis", "iisn",
            ]
            .contains(&k.as_str())
    };
    let kept: Vec<(String, String)> = u
        .query_pairs()
        .filter(|(k, _)| !tracking(k))
        .map(|(k, v)| (k.into_owned(), v.into_owned()))
        .collect();
    u.set_query(None);
    if !kept.is_empty() {
        u.query_pairs_mut().extend_pairs(kept);
    }
    u.into()
}
impl Job {
    /// Tells the jobs of one scan apart: the number, else the address, else what the list shows.
    fn key(&self) -> String {
        if !self.posting_id.is_empty() {
            return self.posting_id.clone();
        }
        if !self.detail.is_empty() {
            return clean_url(&self.detail);
        }
        let shown = [
            Some(&self.title),
            self.location.as_ref(),
            self.department.as_ref(),
            self.requisition.as_ref(),
        ];
        shown
            .map(|x| x.map_or("", |x| x.trim()))
            .join("|")
            .to_lowercase()
    }
    /// Nothing but its place in the list separates this job from another one like it.
    fn anonymous(&self) -> bool {
        self.posting_id.is_empty() && self.detail.is_empty()
    }
}
/// A number may be a JSON string or a JSON number.
fn id_of(v: &Value) -> String {
    let id = opt(v).or_else(|| v.as_u64().map(|n| n.to_string()));
    id.unwrap_or_default().trim().to_owned()
}
fn opt(v: &Value) -> Option<String> {
    v.as_str().map(str::to_owned)
}
fn val(v: &Value) -> String {
    opt(v).unwrap_or_default()
}
trait Adapter {
    fn parse(v: &Value) -> Result<Vec<Job>>;
}
struct Greenhouse;
impl Adapter for Greenhouse {
    fn parse(v: &Value) -> Result<Vec<Job>> {
        let items = v["jobs"].as_array().context("jobs")?;
        ensure!(
            v["meta"]["total"].as_u64() == Some(items.len() as u64),
            "partial board"
        );
        items
            .iter()
            .map(|j| {
                let location = val(&j["location"]["name"]);
                let lower = location.to_lowercase();
                let description =
                    html_escape::decode_html_entities(j["content"].as_str().unwrap_or(""))
                        .into_owned();
                if scraper::Html::parse_fragment(&description)
                    .root_element()
                    .text()
                    .all(|s| s.trim().is_empty())
                {
                    warn!("empty description");
                }
                Ok(Job {
                    posting_id: id_of(&j["id"]),
                    department: opt(&j["departments"][0]["name"]),
                    title: val(&j["title"]),
                    company: opt(&j["company_name"]),
                    explicit_us: Some(
                        lower.contains("united states") || lower.contains("u.s. remote"),
                    ),
                    location: Some(location),
                    requisition: opt(&j["requisition_id"]),
                    description: Some(description),
                    detail: val(&j["absolute_url"]),
                    first_published: opt(&j["first_published"]),
                    dates: opt(&j["first_published"])
                        .map(|d| ("greenhouse.first_published".to_owned(), d))
                        .into_iter()
                        .collect(),
                    updated: opt(&j["updated_at"]),
                    ..Job::default()
                })
            })
            .collect()
    }
}
struct Lever;
impl Adapter for Lever {
    fn parse(v: &Value) -> Result<Vec<Job>> {
        // The configured endpoint returns one complete array. A cursor-style
        // object means a partial page; refuse it instead of treating it as the board.
        if v.get("next").is_some() || v.get("hasNext").is_some() {
            bail!("paginated Lever response is not supported; refusing partial board");
        }
        v.as_array()
            .context("postings")?
            .iter()
            .map(|j| {
                let mut parts = vec![val(&j["descriptionPlain"])];
                for x in j["lists"].as_array().into_iter().flatten() {
                    parts.push(format!("{}\n{}", val(&x["text"]), val(&x["content"])));
                }
                parts.extend([
                    val(&j["additionalPlain"]),
                    val(&j["salaryDescriptionPlain"]),
                ]);
                parts.retain(|s| !s.is_empty());
                Ok(Job {
                    posting_id: id_of(&j["id"]),
                    department: opt(&j["categories"]["department"]),
                    title: val(&j["text"]),
                    location: opt(&j["categories"]["location"]),
                    explicit_us: Some(val(&j["country"]).eq_ignore_ascii_case("us")),
                    description: Some(parts.join("\n")),
                    detail: val(&j["hostedUrl"]),
                    apply: opt(&j["applyUrl"]),
                    employment_type: opt(&j["categories"]["commitment"]),
                    work_arrangement: opt(&j["workplaceType"]),
                    ..Job::default()
                })
            })
            .collect()
    }
}
fn normalize(i: i64, platform: &str, v: &Value, time: &str) -> Result<Value> {
    let jobs = match platform {
        "Greenhouse" => Greenhouse::parse(v)?,
        "Lever" => Lever::parse(v)?,
        _ => bail!("unsupported feed"),
    };
    ensure!(!jobs.is_empty(), "empty feed held for review");
    Ok(json!({"i":i,"time":time,"jobs":jobs}))
}

// ---------------------------------------------------------------- transport

/// Minimal response view so that retry policy can be tested without the network.
#[derive(Debug, Clone, Default)]
struct Response {
    status: u16,
    /// Lower-cased header names.
    headers: HashMap<String, String>,
    body: Vec<u8>,
}
#[derive(Debug, Clone, PartialEq)]
enum TransportError {
    Timeout(String),
    Connect(String),
    Tls(String),
    TooLarge(usize),
    Other(String),
}
impl fmt::Display for TransportError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Timeout(m) => write!(f, "timeout: {m}"),
            Self::Connect(m) => write!(f, "connection error: {m}"),
            Self::Tls(m) => write!(f, "TLS error: {m}"),
            Self::TooLarge(n) => write!(f, "response exceeded size limit ({n} bytes read)"),
            Self::Other(m) => write!(f, "request error: {m}"),
        }
    }
}
impl std::error::Error for TransportError {}
/// The server or network declined a request. Status 0 means no HTTP response.
#[derive(Debug)]
struct Refused {
    status: u16,
    message: String,
}
impl fmt::Display for Refused {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message)
    }
}
impl std::error::Error for Refused {}

trait Transport: Sync {
    /// GET, or POST when a JSON body is given.
    fn fetch(
        &self,
        url: &str,
        body: Option<&Value>,
    ) -> impl Future<Output = Result<Response, TransportError>> + Send;
}

struct HttpTransport {
    client: Client,
    max_bytes: usize,
}
impl HttpTransport {
    fn new(max_bytes: usize) -> Result<Self> {
        let client = Client::builder()
            .user_agent("PilotJobScout/0.1")
            .redirect(reqwest::redirect::Policy::none())
            .pool_max_idle_per_host(2)
            .timeout(Duration::from_secs(40))
            .build()?;
        Ok(Self { client, max_bytes })
    }
}
/// Map a reqwest failure to a retry class. rustls errors are wrapped in
/// io::Error by the connector, so the whole source chain text is inspected.
fn classify(e: &reqwest::Error) -> TransportError {
    let mut chain = e.to_string();
    let mut src = std::error::Error::source(e);
    while let Some(s) = src {
        chain.push_str(": ");
        chain.push_str(&s.to_string());
        src = s.source();
    }
    let lower = chain.to_lowercase();
    if e.is_timeout() {
        TransportError::Timeout(chain)
    } else if [
        "certificate",
        "tls",
        "handshake",
        "corrupt message",
        "invalidcontenttype",
    ]
    .iter()
    .any(|k| lower.contains(k))
    {
        TransportError::Tls(chain)
    } else if e.is_connect() {
        TransportError::Connect(chain)
    } else {
        TransportError::Other(chain)
    }
}
impl Transport for HttpTransport {
    async fn fetch(&self, url: &str, body: Option<&Value>) -> Result<Response, TransportError> {
        let req = match body {
            Some(b) => self.client.post(url).json(b),
            None => self.client.get(url),
        };
        // Taleo's search answers only when the request names a time zone.
        let req = if body.is_some() && url.contains(".taleo.net/") {
            req.header("tz", "GMT-05:00")
                .header("tzname", "America/New_York")
        } else {
            req
        };
        let mut r = req.send().await.map_err(|e| classify(&e))?;
        let status = r.status().as_u16();
        let headers = r
            .headers()
            .iter()
            .map(|(k, v)| {
                (
                    k.as_str().to_ascii_lowercase(),
                    v.to_str().unwrap_or("").to_owned(),
                )
            })
            .collect();
        let mut body = Vec::new();
        if status == 200 {
            if let Some(n) = r.content_length() {
                if n > self.max_bytes as u64 {
                    return Err(TransportError::TooLarge(n as usize));
                }
            }
            while let Some(chunk) = r.chunk().await.map_err(|e| classify(&e))? {
                body.extend_from_slice(&chunk);
                if body.len() > self.max_bytes {
                    return Err(TransportError::TooLarge(body.len()));
                }
            }
        }
        Ok(Response {
            status,
            headers,
            body,
        })
    }
}

#[derive(Clone, Copy)]
struct RetryPolicy {
    attempts: u32,
    /// First backoff; doubles per retry (4 s then 8 s for the live policy).
    backoff: Duration,
}
const LIVE_POLICY: RetryPolicy = RetryPolicy {
    attempts: 3,
    backoff: Duration::from_secs(4),
};

/// Timeouts, connection failures and 502/503/504 are retried with backoff. Every
/// other response, including 403, 429, redirects and Retry-After, is returned at once.
async fn request<T: Transport>(
    t: &T,
    e: &Employer,
    url: &str,
    body: Option<&Value>,
    gate: &Gate,
    policy: RetryPolicy,
) -> Result<Response> {
    let refused = |message| Refused { status: 0, message };
    let mut last = String::new();
    for n in 0..policy.attempts {
        gate.rate.until_ready().await;
        if gate.limited.load(Ordering::Relaxed) {
            bail!(Refused {
                status: 429,
                message: format!(
                    "employer {}: not requested, the platform answered HTTP 429 earlier in this run",
                    e.i
                ),
            });
        }
        match t.fetch(url, body).await {
            Ok(r)
                if [502, 503, 504].contains(&r.status)
                    && !r.headers.contains_key("retry-after") =>
            {
                warn!(status = r.status, i = e.i, attempt = n + 1, "transient");
                last = format!("HTTP {}", r.status);
            }
            Ok(r) => {
                if r.status == 429 {
                    gate.limited.store(true, Ordering::Relaxed);
                }
                return Ok(r);
            }
            Err(x @ (TransportError::Timeout(_) | TransportError::Connect(_))) => {
                warn!(error = %x, i = e.i, attempt = n + 1, "transport");
                last = x.to_string();
            }
            Err(x) => bail!(refused(format!(
                "employer {}: {x}; stopped without retry",
                e.i
            ))),
        }
        if n + 1 < policy.attempts {
            sleep(policy.backoff * (1u32 << n)).await
        }
    }
    bail!(refused(format!(
        "employer {}: retry limit after {} attempts, last error {last}",
        e.i, policy.attempts
    )))
}
fn expect_ok(r: Response, e: &Employer) -> Result<Response> {
    if r.status == 200 {
        return Ok(r);
    }
    let after = r
        .headers
        .get("retry-after")
        .map(|v| format!(" (Retry-After: {v})"))
        .unwrap_or_default();
    bail!(Refused {
        status: r.status,
        message: format!(
            "employer {}: HTTP {}{after} stopped without retry",
            e.i, r.status
        ),
    })
}
/// Fetch one allowlisted feed.
async fn fetch_feed<T: Transport>(
    t: &T,
    e: &Employer,
    gate: &Gate,
    policy: RetryPolicy,
) -> Result<Value> {
    let pilot: Vec<Employer> = serde_json::from_str(PILOT)?;
    ensure!(
        !e.feed.is_empty() && pilot.iter().any(|p| p.i == e.i && p.feed == e.feed),
        "employer {}: outside pilot feed allowlist",
        e.i
    );
    let r = expect_ok(request(t, e, &e.feed, None, gate, policy).await?, e)?;
    ensure!(
        !r.headers.contains_key("link"),
        "employer {}: Link header present, check pagination",
        e.i
    );
    serde_json::from_slice(&r.body)
        .with_context(|| format!("employer {}: response is not valid JSON", e.i))
}

type Gates = HashMap<String, Arc<Gate>>;
/// Spaces out the requests to one platform and stops them for the rest of the run after HTTP 429.
struct Gate {
    rate: DefaultDirectRateLimiter,
    limited: AtomicBool,
}
fn gate(period: Duration) -> Arc<Gate> {
    Arc::new(Gate {
        rate: RateLimiter::direct(Quota::with_period(period).expect("nonzero period")),
        limited: AtomicBool::new(false),
    })
}
/// One gate per platform, using the strictest interval among its employers.
fn build_gates(cfg: &[Employer]) -> Result<Gates> {
    let mut periods = HashMap::<String, u64>::new();
    for e in cfg.iter().filter(|e| [FULL, PARTIAL].contains(&&*e.status)) {
        let n = periods.entry(e.domain()?).or_insert(3);
        *n = (*n).max(e.seconds);
    }
    Ok(periods
        .into_iter()
        .map(|(h, n)| (h, gate(Duration::from_secs(n))))
        .collect())
}

// ---------------------------------------------------------------- checkpoint queue

fn python() -> Command {
    let mut cmd = Command::new(env::var("PYTHON").unwrap_or_else(|_| "python".into()));
    cmd.env("PYTHONUTF8", "1").kill_on_drop(true);
    cmd
}
/// Wait for a child process; dropping it on timeout kills it (`kill_on_drop`).
async fn finish(child: Child, limit: Duration, what: &str) -> Result<Output> {
    match timeout(limit, child.wait_with_output()).await {
        Ok(out) => Ok(out?),
        Err(_) => bail!("{what} timed out after {} s", limit.as_secs_f32()),
    }
}
/// The final stderr line names the error; the traceback above it is noise.
fn last_line(stderr: &[u8]) -> String {
    let s = String::from_utf8_lossy(stderr);
    let line = s.trim().lines().last().unwrap_or("");
    line.chars().take(500).collect()
}
async fn init_queue(pool: &SqlitePool) -> Result<()> {
    sqlx::query("CREATE TABLE IF NOT EXISTS queue(k TEXT PRIMARY KEY,payload TEXT,done INTEGER)")
        .execute(pool)
        .await?;
    sqlx::query(
        "CREATE TABLE IF NOT EXISTS quarantine(k TEXT PRIMARY KEY,payload TEXT,reason TEXT,at TEXT)",
    )
    .execute(pool)
    .await?;
    sqlx::query("CREATE TABLE IF NOT EXISTS details(k TEXT,pid TEXT,job TEXT,PRIMARY KEY(k,pid))")
        .execute(pool)
        .await?;
    sqlx::query("CREATE TABLE IF NOT EXISTS failures(run TEXT,i INTEGER,at TEXT,error TEXT)")
        .execute(pool)
        .await?;
    Ok(())
}
#[derive(Debug, PartialEq)]
enum Outcome {
    Committed,
    Quarantined(String),
}
/// Move a rejected batch out of the pending set without touching history.
async fn quarantine(pool: &SqlitePool, key: &str, payload: &str, reason: &str) -> Result<()> {
    let mut tx = pool.begin().await?;
    sqlx::query("INSERT OR REPLACE INTO quarantine VALUES(?,?,?,?)")
        .bind(key)
        .bind(payload)
        .bind(reason)
        .bind(chrono::Utc::now().to_rfc3339())
        .execute(&mut *tx)
        .await?;
    sqlx::query("UPDATE queue SET done=2,payload='' WHERE k=?")
        .bind(key)
        .execute(&mut *tx)
        .await?;
    tx.commit().await?;
    Ok(())
}
/// Hand one batch to the shared history writer. A validation rejection
/// (exit 3) is quarantined; any other failure leaves the batch pending.
async fn commit(pool: &SqlitePool, key: &str, payload: &str) -> Result<Outcome> {
    let mut p = python()
        .args(["history.py", "stdin"])
        .stdin(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .context("start history writer")?;
    let mut writer = p.stdin.take().context("stdin")?;
    // A write error means the writer already exited; its status and stderr say why.
    let _ = timeout(HISTORY_LIMIT, writer.write_all(payload.as_bytes())).await;
    drop(writer);
    let out = finish(p, HISTORY_LIMIT, "history writer").await?;
    let tail = last_line(&out.stderr);
    match out.status.code() {
        Some(0) => {
            sqlx::query("UPDATE queue SET done=1,payload='' WHERE k=?")
                .bind(key)
                .execute(pool)
                .await?;
            Ok(Outcome::Committed)
        }
        Some(HISTORY_REJECTED) => {
            quarantine(pool, key, payload, &tail).await?;
            warn!(key, reason = %tail, "history rejected snapshot, quarantined");
            Ok(Outcome::Quarantined(tail))
        }
        _ => bail!(
            "{key}: history writer failed ({}), batch left pending: {tail}",
            out.status
        ),
    }
}
async fn collect<T: Transport>(
    pool: &SqlitePool,
    t: &T,
    e: &Employer,
    gate: &Gate,
    run: &str,
    policy: RetryPolicy,
    known: &HashSet<(i64, String)>,
) -> Result<()> {
    let key = format!("{run}/{}", e.i);
    match sqlx::query_scalar::<_, i64>("SELECT done FROM queue WHERE k=?")
        .bind(&key)
        .fetch_optional(pool)
        .await?
    {
        Some(1) => return Ok(()),
        Some(2) => bail!(
            "employer {}: batch {key} was quarantined; inspect it or use a new run ID",
            e.i
        ),
        Some(_) => bail!("employer {}: batch {key} is still pending", e.i),
        None => {}
    }
    let data = if boards::supported(e) {
        let saved = Some(boards::Saved { pool, key: &key });
        let budget = boards::detail_budget()?;
        if e.sitemap.is_empty() {
            boards::collect(t, e, gate, policy, known, budget, saved).await?
        } else {
            sitemap::collect(t, e, gate, policy, known, budget, saved).await?
        }
    } else if e.feed.is_empty() {
        gate.rate.until_ready().await;
        let child = python()
            .arg("browser.py")
            .arg(e.i.to_string())
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()?;
        let what = format!("employer {}: browser", e.i);
        let out = finish(child, BROWSER_LIMIT, &what).await?;
        ensure!(
            out.status.success(),
            "employer {}: browser failed: {}",
            e.i,
            last_line(&out.stderr)
        );
        serde_json::from_slice::<Value>(&out.stdout)
            .with_context(|| format!("employer {}: browser output", e.i))?
    } else {
        let v = fetch_feed(t, e, gate, policy).await?;
        normalize(e.i, &e.platform, &v, &chrono::Utc::now().to_rfc3339())
            .with_context(|| format!("employer {}: feed rejected", e.i))?
    };
    let s = data.to_string();
    sqlx::query("INSERT INTO queue VALUES (?,?,0)")
        .bind(&key)
        .bind(&s)
        .execute(pool)
        .await?;
    // The whole batch is in the queue now, so the single descriptions are no longer needed.
    sqlx::query("DELETE FROM details WHERE k=?")
        .bind(&key)
        .execute(pool)
        .await?;
    match commit(pool, &key, &s).await? {
        Outcome::Committed => {
            info!(i = e.i, "committed");
            // The pages read before a refusal are stored. The refusal still counts as a failure.
            match data["board"]["refused"].as_str() {
                Some(why) => bail!("{why}"),
                None => Ok(()),
            }
        }
        Outcome::Quarantined(why) => bail!("employer {}: snapshot quarantined: {why}", e.i),
    }
}
/// Collect the given employers, one at a time per platform and up to six platforms at once,
/// so that a platform with many employers does not hold up the others.
/// Returns the failing employer IDs with their errors.
async fn collect_all<T: Transport>(
    pool: &SqlitePool,
    t: &T,
    cfg: &[&Employer],
    gates: &Gates,
    run: &str,
    policy: RetryPolicy,
    known: &HashSet<(i64, String)>,
) -> Vec<(i64, String)> {
    let mut platforms = BTreeMap::<String, Vec<&Employer>>::new();
    for e in cfg {
        platforms
            .entry(e.domain().unwrap_or_default())
            .or_default()
            .push(e);
    }
    let tasks = platforms.into_iter().map(|(host, employers)| async move {
        let mut failed = Vec::new();
        for e in employers {
            let result = match gates.get(&host) {
                Some(g) => collect(pool, t, e, g, run, policy, known).await,
                None => Err(anyhow::anyhow!("employer {}: no rate gate for host", e.i)),
            };
            if let Err(err) = result {
                error!(i = e.i, error = %format!("{err:#}"), "collection failed");
                failed.push((e.i, format!("{err:#}")));
            }
        }
        failed
    });
    let failures: Vec<_> = stream::iter(tasks).buffer_unordered(6).collect().await;
    let mut failures = failures.concat();
    failures.sort();
    failures
}

/// Postings whose description is already stored, so it need not be read again.
async fn known_postings(history: &std::path::Path) -> Result<HashSet<(i64, String)>> {
    if !history.exists() {
        return Ok(HashSet::new());
    }
    let opts = sqlx::sqlite::SqliteConnectOptions::new()
        .filename(history)
        .read_only(true)
        .busy_timeout(Duration::from_secs(30));
    let pool = SqlitePool::connect_with(opts).await?;
    // Jobs without a number are found again by their address. Older databases lack these columns.
    let new: i64 = sqlx::query_scalar(
        "SELECT count(*) FROM pragma_table_info('jobs') WHERE name='official_id'",
    )
    .fetch_one(&pool)
    .await?;
    let more = match new {
        0 => "NULL,NULL",
        _ => "official_id,CASE WHEN id_source NOT IN ('official posting ID','job URL identifier') THEN detail END",
    };
    let sql = format!(
        "SELECT i,pid,{more} FROM jobs WHERE description<>'' AND status IN ('listed','missing')"
    );
    let rows: Vec<(i64, String, Option<String>, Option<String>)> =
        sqlx::query_as(sqlx::AssertSqlSafe(sql))
            .fetch_all(&pool)
            .await?;
    let outside: Vec<(i64, String)> =
        sqlx::query_as("SELECT i,?1||url FROM candidates WHERE event LIKE ?1||'%'")
            .bind(sitemap::OUTSIDE)
            .fetch_all(&pool)
            .await?;
    pool.close().await;
    let keys = rows.into_iter().flat_map(|(i, pid, number, detail)| {
        let url = detail.map(|u| clean_url(&u));
        [Some(pid), number, url]
            .into_iter()
            .flatten()
            .map(move |k| (i, k))
    });
    Ok(keys.chain(outside).collect())
}

// ---------------------------------------------------------------- entry point

/// employers.json is the one source. The file beside the program must equal the copy it was
/// built with, so no employer or address can be added without a reviewed build.
fn load_config(file: &[u8]) -> Result<Vec<Employer>> {
    let ours: Value = serde_json::from_slice(file).context("employers.json")?;
    ensure!(
        ours == serde_json::from_str::<Value>(PILOT)?,
        "pilot scope or route changed: employers.json differs from the one this program was built with"
    );
    let cfg: Vec<Employer> = serde_json::from_value(ours)?;
    ensure!(
        cfg.len() == 100
            && cfg.iter().zip(0..).all(|(e, i)| e.i == i && e.seconds >= 3)
            && cfg.iter().all(|e| {
                let mut urls = [&e.feed, &e.board, &e.sample, &e.sitemap].into_iter();
                let readable = match e.status.as_str() {
                    FULL => !e.feed.is_empty() || boards::supported(e),
                    PARTIAL => !e.sample.is_empty() || boards::supported(e),
                    _ => true,
                };
                readable && urls.all(|u| u.is_empty() || u.starts_with("https://"))
            }),
        "employers.json: expected the 100 pilot employers with usable https addresses"
    );
    Ok(cfg)
}
/// Exclusive per-queue lock so that two collectors never share a checkpoint queue.
fn lock_queue(filename: &str) -> Result<std::fs::File> {
    let path = format!("{filename}.lock");
    let f = std::fs::OpenOptions::new()
        .create(true)
        .truncate(false)
        .write(true)
        .open(&path)
        .with_context(|| format!("open {path}"))?;
    match f.try_lock() {
        Ok(()) => Ok(f),
        Err(std::fs::TryLockError::WouldBlock) => {
            bail!("another collector is using {filename}; refusing overlapping execution")
        }
        Err(std::fs::TryLockError::Error(e)) => Err(e).context(path),
    }
}
#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt()
        .json()
        .with_writer(std::io::stderr)
        .init();
    let args: Vec<String> = env::args().collect();
    let cfg = load_config(&std::fs::read("employers.json")?)?;
    // Fail now and not in the middle of a run.
    std::sync::LazyLock::force(&boards::FOCUS);
    if args.get(1).map(String::as_str) == Some("replay") {
        let data: Vec<Value> = serde_json::from_slice(&std::fs::read("first.json")?)?;
        for v in data {
            let i = v["i"].as_i64().context("id")?;
            let e = cfg.iter().find(|x| x.i == i).context("unknown")?;
            println!(
                "{}",
                normalize(i, &e.platform, &v["obj"], &val(&v["time"]))?
            );
        }
        return Ok(());
    }
    let ingest = args.get(1).map(String::as_str) == Some("ingest");
    ensure!(
        ingest || args.get(1).map(String::as_str) == Some("collect"),
        "collect RUN_ID [--boards] [--browser] [--only 5,10], replay or ingest RUN_ID"
    );
    ensure!(
        env::var_os("SCOUT_DB").is_some() && env::var_os("SCOUT_QUEUE").is_some(),
        "set SCOUT_DB and SCOUT_QUEUE; the bundled history.sqlite is a fixed baseline"
    );
    let run = args.get(2).context("unique run id")?;
    ensure!(
        !run.is_empty()
            && run
                .chars()
                .all(|x| x.is_ascii_alphanumeric() || x == '-' || x == '_'),
        "invalid run ID"
    );
    let filename = env::var("SCOUT_QUEUE")?;
    let _lock = lock_queue(&filename)?;
    let opts = sqlx::sqlite::SqliteConnectOptions::new()
        .filename(&filename)
        .create_if_missing(true)
        .busy_timeout(Duration::from_secs(30));
    let pool = sqlx::sqlite::SqlitePoolOptions::new()
        .max_connections(1)
        .connect_with(opts)
        .await?;
    sqlx::query("CREATE TABLE IF NOT EXISTS binding(id INTEGER PRIMARY KEY,history TEXT)")
        .execute(&pool)
        .await?;
    let history = std::env::current_dir()?.join(env::var("SCOUT_DB")?);
    let path = history.to_string_lossy().to_string();
    sqlx::query("INSERT OR IGNORE INTO binding VALUES(1,?)")
        .bind(&path)
        .execute(&pool)
        .await?;
    let stored: String = sqlx::query_scalar("SELECT history FROM binding WHERE id=1")
        .fetch_one(&pool)
        .await?;
    ensure!(
        stored == path,
        "wrong history database for checkpoint queue (bound to {stored})"
    );
    init_queue(&pool).await?;
    let mut failures = Vec::new();
    for (k, s) in sqlx::query_as::<_, (String, String)>(
        "SELECT k,payload FROM queue WHERE done=0 ORDER BY rowid",
    )
    .fetch_all(&pool)
    .await?
    {
        // A non-validation failure aborts: history is unavailable and the batch stays pending.
        if let Outcome::Quarantined(why) = commit(&pool, &k, &s).await? {
            let emp = k
                .rsplit('/')
                .next()
                .and_then(|x| x.parse::<i64>().ok())
                .unwrap_or(-1);
            failures.push((
                emp,
                format!("employer {emp}: pending {k} quarantined: {why}"),
            ));
        }
    }
    if ingest {
        let captures: Vec<Value> = serde_json::from_slice(&std::fs::read("first.json")?)?;
        for v in captures {
            let i = v["i"].as_i64().context("id")?;
            let e = cfg.iter().find(|e| e.i == i).context("employer")?;
            let payload = normalize(i, &e.platform, &v["obj"], &val(&v["time"]))?.to_string();
            let k = format!("{run}/{i}");
            let insert = sqlx::query("INSERT OR IGNORE INTO queue VALUES(?,?,0)")
                .bind(&k)
                .bind(&payload)
                .execute(&pool)
                .await?;
            if insert.rows_affected() == 1 {
                if let Outcome::Quarantined(why) = commit(&pool, &k, &payload).await? {
                    failures.push((i, why));
                }
            }
        }
    } else {
        let transport = HttpTransport::new(MAX_BODY_BYTES)?;
        let gates = build_gates(&cfg)?;
        let flag = |name| args.iter().any(|x| x == name);
        let only: Option<HashSet<i64>> = match args.iter().position(|x| x == "--only") {
            None => None,
            Some(n) => {
                let ids = args.get(n + 1).context("--only needs employer IDs")?;
                let ids: Result<_, _> = ids.split(',').map(str::parse).collect();
                Some(ids.context("--only needs employer IDs such as 5,10")?)
            }
        };
        let chosen: Vec<&Employer> = cfg
            .iter()
            .filter(|e| only.as_ref().is_none_or(|ids| ids.contains(&e.i)))
            .filter(|e| match e.status.as_str() {
                FULL | PARTIAL if boards::supported(e) => flag("--boards"),
                FULL => true,
                PARTIAL => flag("--browser"),
                _ => false,
            })
            .collect();
        ensure!(!chosen.is_empty(), "no readable employer selected");
        let known = known_postings(&history).await?;
        failures.extend(
            collect_all(&pool, &transport, &chosen, &gates, run, LIVE_POLICY, &known).await,
        );
    }
    for (i, error) in &failures {
        sqlx::query("INSERT INTO failures VALUES(?,?,?,?)")
            .bind(run)
            .bind(i)
            .bind(chrono::Utc::now().to_rfc3339())
            .bind(error)
            .execute(&pool)
            .await?;
    }
    let ids: Vec<i64> = failures.iter().map(|f| f.0).collect();
    ensure!(
        failures.is_empty(),
        "{} failures, employers {ids:?}: {failures:?}",
        failures.len()
    );
    Ok(())
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use std::{
        collections::VecDeque,
        sync::{atomic::AtomicUsize, Mutex},
        time::Instant,
    };
    use tokio::{
        io::{AsyncReadExt, AsyncWriteExt},
        net::TcpListener,
    };

    #[test]
    fn captured_counts_and_clocks() {
        let fixtures: Vec<Value> = serde_json::from_str(include_str!("../first.json")).unwrap();
        assert_eq!(fixtures.len(), 2);
        for v in fixtures {
            let i = v["i"].as_i64().unwrap();
            let jobs = match i {
                80 => Greenhouse::parse(&v["obj"]),
                63 => Lever::parse(&v["obj"]),
                _ => panic!("unexpected feed"),
            }
            .unwrap();
            assert_eq!(jobs.len(), if i == 80 { 227 } else { 14 });
            assert_eq!(
                jobs.iter().filter(|j| j.explicit_us == Some(true)).count(),
                if i == 80 { 103 } else { 14 }
            );
            assert!(jobs
                .iter()
                .all(|j| j.description.as_deref() != Some("") && j.detail.starts_with("https://")));
            assert!(jobs
                .iter()
                .all(|j| j.first_published.is_some() == (i == 80)));
        }
    }
    #[test]
    fn incomplete() {
        assert!(Greenhouse::parse(&json!({"jobs":[],"meta":{"total":2}})).is_err())
    }
    #[test]
    fn creation_is_not_publication() {
        let j = Lever::parse(&json!([{"id":"abc","createdAt":123}])).unwrap();
        assert!(j[0].first_published.is_none())
    }

    // ---- schema, dates and pagination
    #[test]
    fn wrong_schema_is_rejected() {
        assert!(Greenhouse::parse(&json!({"postings":[]})).is_err());
        assert!(Lever::parse(&json!({"jobs":[]})).is_err());
        assert!(normalize(80, "Workday", &json!({}), "t").is_err());
        let empty = normalize(63, "Lever", &json!([]), "2026-12-13T00:00:00Z");
        assert!(format!("{:#}", empty.unwrap_err()).contains("empty feed"));
    }
    #[test]
    fn feed_jobs_without_a_number_are_kept() {
        let v = json!({"jobs":[{"title":"x","absolute_url":"https://x.invalid/a?utm_source=b&id=7"},
            {"id":"12","title":"y"}],"meta":{"total":2}});
        let jobs = Greenhouse::parse(&v).unwrap();
        assert_eq!(
            (jobs[0].posting_id.as_str(), jobs[1].posting_id.as_str()),
            ("", "12")
        );
        assert_eq!(jobs[0].key(), "https://x.invalid/a?id=7");
        let jobs = Lever::parse(&json!([{"text":"no id","categories":{"department":"Ops"}}]));
        assert_eq!(jobs.unwrap()[0].key(), "no id||ops|");
    }
    #[test]
    fn malformed_dates_pass_through_unpromoted() {
        // Rust keeps the raw source value; history.py's original()/clock() refuse it.
        let v = json!({"meta":{"total":1},"jobs":[{"id":1,"title":"t","location":{"name":"United States"},
            "content":"&lt;p&gt;x&lt;/p&gt;","absolute_url":"https://x.invalid/1","first_published":"13/12/2026","updated_at":null}]});
        let j = Greenhouse::parse(&v).unwrap();
        assert_eq!(j[0].first_published.as_deref(), Some("13/12/2026"));
        assert!(j[0].updated.is_none());
        assert_eq!(j[0].description.as_deref(), Some("<p>x</p>"));
    }
    #[test]
    fn failed_pagination_and_repeated_cursors_are_refused() {
        // Declared total larger than returned items: partial board.
        let v = json!({"meta":{"total":3},"jobs":[{"id":1},{"id":2}]});
        assert!(format!("{:#}", Greenhouse::parse(&v).unwrap_err()).contains("partial"));
        // Cursor-shaped Lever responses (including a cursor that repeats) never become a board.
        for page in [
            json!({"data":[{"id":"a"}],"hasNext":true,"next":"a"}),
            json!({"data":[],"next":"a"}),
        ] {
            assert!(format!("{:#}", Lever::parse(&page).unwrap_err()).contains("paginated"));
        }
    }

    // ---- injected transport
    pub struct Mock {
        script: Mutex<VecDeque<Result<Response, TransportError>>>,
        pub calls: AtomicUsize,
    }
    impl Mock {
        pub fn new(items: Vec<Result<Response, TransportError>>) -> Self {
            Self {
                script: Mutex::new(items.into()),
                calls: AtomicUsize::new(0),
            }
        }
    }
    impl Transport for Mock {
        async fn fetch(&self, _: &str, _: Option<&Value>) -> Result<Response, TransportError> {
            self.calls.fetch_add(1, Ordering::SeqCst);
            let next = self.script.lock().unwrap().pop_front();
            next.unwrap_or_else(|| Err(TransportError::Other("script exhausted".into())))
        }
    }
    pub fn status(code: u16, headers: &[(&str, &str)]) -> Result<Response, TransportError> {
        Ok(Response {
            status: code,
            headers: headers
                .iter()
                .map(|(k, v)| (k.to_string(), v.to_string()))
                .collect(),
            body: b"{}".to_vec(),
        })
    }
    pub fn ok(body: &Value) -> Result<Response, TransportError> {
        Ok(Response {
            status: 200,
            headers: HashMap::new(),
            body: body.to_string().into_bytes(),
        })
    }
    fn pilot() -> Vec<Employer> {
        serde_json::from_str(include_str!("../employers.json")).unwrap()
    }
    pub fn employer(i: i64) -> Employer {
        pilot().into_iter().find(|e| e.i == i).unwrap()
    }
    fn flexport() -> Employer {
        employer(80)
    }
    pub const FAST: RetryPolicy = RetryPolicy {
        attempts: 3,
        backoff: Duration::from_millis(1),
    };
    async fn run(script: Vec<Result<Response, TransportError>>) -> (Result<Value>, usize) {
        let m = Mock::new(script);
        let g = gate(Duration::from_millis(1));
        let r = fetch_feed(&m, &flexport(), &g, FAST).await;
        (r, m.calls.load(Ordering::SeqCst))
    }
    fn msg(r: Result<Value>) -> String {
        format!("{:#}", r.unwrap_err())
    }

    #[tokio::test]
    async fn limits_and_denials_stop_without_retry() {
        for (code, hdr) in [
            (403, vec![]),
            (401, vec![]),
            (429, vec![("retry-after", "120")]),
            (429, vec![]),
            (301, vec![("location", "https://elsewhere.invalid/")]),
            (503, vec![("retry-after", "30")]),
            (404, vec![]),
        ] {
            let (r, calls) = run(vec![status(code, &hdr), ok(&json!([]))]).await;
            assert_eq!(calls, 1, "HTTP {code} must not be retried");
            let m = msg(r);
            assert!(
                m.contains("employer 80") && m.contains(&code.to_string()),
                "{m}"
            );
            if hdr.iter().any(|h| h.0 == "retry-after") {
                assert!(m.contains("Retry-After"), "{m}");
            }
        }
    }
    #[tokio::test]
    async fn transient_statuses_and_connection_errors_retry_then_succeed() {
        let body = json!({"meta":{"total":0},"jobs":[]});
        let (r, calls) = run(vec![
            status(503, &[]),
            Err(TransportError::Connect("refused".into())),
            ok(&body),
        ])
        .await;
        assert_eq!(r.unwrap(), body);
        assert_eq!(calls, 3);
        let (r, calls) = run(vec![Err(TransportError::Timeout("slow".into())), ok(&body)]).await;
        assert!(r.is_ok());
        assert_eq!(calls, 2);
    }
    #[tokio::test]
    async fn retry_exhaustion_reports_employer() {
        let (r, calls) = run(vec![status(503, &[]), status(502, &[]), status(504, &[])]).await;
        assert_eq!(calls, 3);
        let m = msg(r);
        assert!(
            m.contains("employer 80") && m.contains("retry limit") && m.contains("504"),
            "{m}"
        );
    }
    #[tokio::test]
    async fn backoff_doubles() {
        let m = Mock::new(vec![status(503, &[]), status(503, &[]), status(503, &[])]);
        let g = gate(Duration::from_millis(1));
        let p = RetryPolicy {
            attempts: 3,
            backoff: Duration::from_millis(40),
        };
        let start = Instant::now();
        assert!(fetch_feed(&m, &flexport(), &g, p).await.is_err());
        // 40 ms + 80 ms between three attempts, no sleep after the last.
        let took = start.elapsed();
        assert!(
            took >= Duration::from_millis(120) && took < Duration::from_millis(1500),
            "{took:?}"
        );
    }
    #[tokio::test]
    async fn tls_size_schema_and_pagination_errors_stop() {
        for (item, want) in [
            (
                Err(TransportError::Tls("invalid peer certificate".into())),
                "TLS",
            ),
            (
                Err(TransportError::TooLarge(MAX_BODY_BYTES + 1)),
                "size limit",
            ),
            (
                Err(TransportError::Other("builder".into())),
                "request error",
            ),
            (
                Ok(Response {
                    status: 200,
                    headers: HashMap::new(),
                    body: b"<html>blocked</html>".to_vec(),
                }),
                "not valid JSON",
            ),
            (
                Ok(Response {
                    status: 200,
                    headers: [(
                        "link".to_string(),
                        "<https://x.invalid?page=2>; rel=\"next\"".to_string(),
                    )]
                    .into(),
                    body: b"[]".to_vec(),
                }),
                "pagination",
            ),
        ] {
            let (r, calls) = run(vec![item, ok(&json!([]))]).await;
            assert_eq!(calls, 1);
            let m = msg(r);
            assert!(m.contains(want) && m.contains("employer 80"), "{m}");
        }
    }
    #[tokio::test]
    async fn allowlist_is_enforced_before_any_request() {
        let mut e = flexport();
        e.feed = "https://boards-api.greenhouse.io/v1/boards/other/jobs".into();
        let m = Mock::new(vec![ok(&json!([]))]);
        let r = fetch_feed(&m, &e, &gate(Duration::from_millis(1)), FAST).await;
        assert!(msg(r).contains("allowlist"));
        assert_eq!(m.calls.load(Ordering::SeqCst), 0);
    }
    #[tokio::test]
    async fn tenants_on_one_host_share_a_rate_gate() {
        let mut cfg = pilot();
        let host = |i: i64| employer(i).domain().unwrap();
        assert_ne!(host(80), host(63));
        // Tenants of one platform share its gate, whatever their subdomain.
        assert_eq!(host(13), "myworkdayjobs.com");
        assert_eq!(host(13), host(89));
        assert_eq!(host(8), host(68));
        // Employers that are never contacted need no gate. The stricter interval wins.
        cfg[0].board = "https://a.example.invalid/a".into();
        cfg[1].board = "https://b.example.invalid/b".into();
        cfg[1].seconds = 9;
        let gates = build_gates(&cfg).unwrap();
        assert!(!gates.contains_key("missouristate.edu") && !gates.contains_key("cbre.com"));
        let g = &gates["example.invalid"];
        assert!(g.rate.check().is_ok());
        assert!(
            g.rate.check().is_err(),
            "second request inside the interval must wait"
        );
        // Timing: one shared gate serializes both tenants.
        let shared = gate(Duration::from_millis(150));
        let start = Instant::now();
        let (a, b) = (shared.clone(), shared.clone());
        tokio::join!(async { a.rate.until_ready().await }, async {
            b.rate.until_ready().await
        });
        shared.rate.until_ready().await;
        assert!(
            start.elapsed() >= Duration::from_millis(280),
            "{:?}",
            start.elapsed()
        );
    }
    #[tokio::test]
    async fn failures_are_reported_per_employer_without_queue_writes() {
        let opts = sqlx::sqlite::SqliteConnectOptions::new().in_memory(true);
        let pool = sqlx::sqlite::SqlitePoolOptions::new()
            .max_connections(1)
            .connect_with(opts)
            .await
            .unwrap();
        init_queue(&pool).await.unwrap();
        let cfg = pilot();
        let gates: Gates = [63, 80]
            .map(|i| {
                (
                    employer(i).domain().unwrap(),
                    gate(Duration::from_millis(1)),
                )
            })
            .into();
        let m = Mock::new(vec![
            status(403, &[]),
            Err(TransportError::Tls("handshake".into())),
        ]);
        let feeds: Vec<&Employer> = cfg.iter().filter(|e| !e.feed.is_empty()).collect();
        let none = HashSet::new();
        let failures = collect_all(&pool, &m, &feeds, &gates, "t1", FAST, &none).await;
        assert_eq!(
            failures.iter().map(|f| f.0).collect::<Vec<_>>(),
            vec![63, 80]
        );
        assert!(failures
            .iter()
            .all(|f| f.1.contains(&format!("employer {}", f.0))));
        let n: i64 = sqlx::query_scalar("SELECT count(*) FROM queue")
            .fetch_one(&pool)
            .await
            .unwrap();
        assert_eq!(n, 0, "nothing may be checkpointed for a failed fetch");
        // A quarantined key is an error on resume, never a silent skip.
        sqlx::query("INSERT INTO queue VALUES('t1/80','',2)")
            .execute(&pool)
            .await
            .unwrap();
        let m = Mock::new(vec![]);
        let e = flexport();
        let r = collect(
            &pool,
            &m,
            &e,
            &gate(Duration::from_millis(1)),
            "t1",
            FAST,
            &none,
        )
        .await;
        assert!(format!("{:#}", r.unwrap_err()).contains("quarantined"));
        assert_eq!(m.calls.load(Ordering::SeqCst), 0);
    }

    #[tokio::test]
    async fn a_rate_limit_stops_the_platform_for_the_run() {
        let g = gate(Duration::from_millis(1));
        let m = Mock::new(vec![status(429, &[]), ok(&json!({}))]);
        let ask = |i| {
            let (m, g, e) = (&m, &g, employer(i));
            async move { request(m, &e, "https://x.invalid/", None, g, FAST).await }
        };
        assert_eq!(ask(13).await.unwrap().status, 429);
        let next = format!("{:#}", ask(18).await.unwrap_err());
        assert!(
            next.contains("employer 18: not requested") && next.contains("429"),
            "{next}"
        );
        assert_eq!(m.calls.load(Ordering::SeqCst), 1);
    }

    // ---- real reqwest transport against local sockets (no external network)
    async fn serve_once(response: Vec<u8>) -> String {
        let l = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = l.local_addr().unwrap();
        tokio::spawn(async move {
            if let Ok((mut s, _)) = l.accept().await {
                let mut buf = [0u8; 4096];
                let _ = s.read(&mut buf).await;
                let _ = s.write_all(&response).await;
                let _ = s.shutdown().await;
            }
        });
        addr.to_string()
    }
    #[tokio::test]
    async fn http_body_limit_is_enforced() {
        let t = HttpTransport::new(1000).unwrap();
        let mut declared =
            b"HTTP/1.1 200 OK\r\nContent-Length: 5000\r\nConnection: close\r\n\r\n".to_vec();
        declared.extend(vec![b'x'; 5000]);
        let a = serve_once(declared).await;
        assert!(matches!(
            t.fetch(&format!("http://{a}/"), None).await,
            Err(TransportError::TooLarge(5000))
        ));
        let mut streamed = b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n".to_vec();
        streamed.extend(vec![b'x'; 5000]);
        let a = serve_once(streamed).await;
        assert!(
            matches!(t.fetch(&format!("http://{a}/"), None).await, Err(TransportError::TooLarge(n)) if n > 1000)
        );
        let a = serve_once(
            b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n[]".to_vec(),
        )
        .await;
        let r = t.fetch(&format!("http://{a}/"), None).await.unwrap();
        assert_eq!((r.status, r.body), (200, b"[]".to_vec()));
    }
    #[tokio::test]
    async fn http_retry_after_and_redirects_are_surfaced() {
        let t = HttpTransport::new(1000).unwrap();
        let a = serve_once(b"HTTP/1.1 429 Too Many Requests\r\nRetry-After: 60\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".to_vec()).await;
        let r = t.fetch(&format!("http://{a}/"), None).await.unwrap();
        assert_eq!(r.status, 429);
        assert_eq!(r.headers.get("retry-after").map(String::as_str), Some("60"));
        let a = serve_once(b"HTTP/1.1 302 Found\r\nLocation: https://login.invalid/\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".to_vec()).await;
        assert_eq!(
            t.fetch(&format!("http://{a}/"), None).await.unwrap().status,
            302,
            "redirects are not followed"
        );
    }
    #[tokio::test]
    async fn http_connection_and_tls_errors_are_classified() {
        let t = HttpTransport::new(1000).unwrap();
        let l = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let closed = l.local_addr().unwrap();
        drop(l);
        let r = t.fetch(&format!("http://{closed}/"), None).await;
        assert!(matches!(r, Err(TransportError::Connect(_))), "{r:?}");
        // A plain-text server behind an https URL fails the TLS handshake.
        let a = serve_once(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n[]".to_vec()).await;
        let r = t.fetch(&format!("https://{a}/"), None).await;
        assert!(matches!(r, Err(TransportError::Tls(_))), "{r:?}");
    }
    #[tokio::test]
    async fn hung_child_process_is_stopped() {
        let child = python()
            .args(["-c", "import time;time.sleep(60)"])
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
        let start = Instant::now();
        let r = finish(child, Duration::from_millis(200), "probe").await;
        assert!(format!("{:#}", r.unwrap_err()).contains("probe timed out"));
        assert!(start.elapsed() < Duration::from_secs(10));
    }
    #[test]
    fn config_scope_and_queue_lock_are_enforced() {
        let orig: Value = serde_json::from_str(PILOT).unwrap();
        let load = |v: &Value| load_config(v.to_string().as_bytes());
        let cfg = load(&orig).unwrap();
        assert_eq!(cfg.len(), 100);
        // Whatever the file claims to be readable has an adapter or a feed.
        assert!(cfg
            .iter()
            .all(|e| e.status != FULL || !e.feed.is_empty() || boards::supported(e)));
        let elsewhere = json!("https://other.example.invalid/x");
        for (key, value) in [
            ("seconds", json!(2)),
            ("sample", elsewhere.clone()),
            ("board", elsewhere.clone()),
            ("feed", elsewhere),
            ("status", json!(FULL)),
        ] {
            let mut changed = orig.clone();
            changed[3][key] = value;
            assert!(load(&changed).is_err(), "{key}");
        }
        let mut expanded = orig.clone();
        let extra = orig[0].clone();
        expanded.as_array_mut().unwrap().push(extra);
        assert!(load(&expanded).is_err());

        let dir = std::env::temp_dir().join(format!("jobscout_lock_{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let q = dir.join("checkpoints.db");
        let qs = q.to_string_lossy().to_string();
        let held = lock_queue(&qs).unwrap();
        let second = lock_queue(&qs);
        assert!(format!("{:#}", second.unwrap_err()).contains("refusing overlapping execution"));
        drop(held);
        assert!(lock_queue(&qs).is_ok());
        let _ = std::fs::remove_dir_all(&dir);
    }
    #[tokio::test]
    async fn quarantine_preserves_bad_payload_and_clears_pending_slot() {
        let opts = sqlx::sqlite::SqliteConnectOptions::new().in_memory(true);
        let pool = sqlx::sqlite::SqlitePoolOptions::new()
            .max_connections(1)
            .connect_with(opts)
            .await
            .unwrap();
        init_queue(&pool).await.unwrap();
        sqlx::query("INSERT INTO queue VALUES('bad/80','{\"broken\":true}',0)")
            .execute(&pool)
            .await
            .unwrap();
        quarantine(
            &pool,
            "bad/80",
            "{\"broken\":true}",
            "over 30 percent missing",
        )
        .await
        .unwrap();
        let (done, payload): (i64, String) =
            sqlx::query_as("SELECT done,payload FROM queue WHERE k='bad/80'")
                .fetch_one(&pool)
                .await
                .unwrap();
        assert_eq!((done, payload.as_str()), (2, ""));
        let (saved, reason): (String, String) =
            sqlx::query_as("SELECT payload,reason FROM quarantine WHERE k='bad/80'")
                .fetch_one(&pool)
                .await
                .unwrap();
        assert_eq!(saved, "{\"broken\":true}");
        assert!(reason.contains("30 percent"));
    }
}
