//! Pilot collector. Reads the two allowlisted public feeds, with `--boards` the full
//! Workday, Oracle and iCIMS boards, and with `--browser` the remaining detail probes
//! through `browser.py`. Checkpoints each employer batch in SQLite and hands it to
//! `history.py stdin`.
mod boards;
use anyhow::{bail, ensure, Context, Result};
use futures::{stream, StreamExt};
use governor::{DefaultDirectRateLimiter, Quota, RateLimiter};
use reqwest::{Client, Url};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sqlx::SqlitePool;
use std::{
    collections::{HashMap, HashSet},
    env, fmt,
    future::Future,
    process::{Output, Stdio},
    sync::Arc,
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
/// The only network feeds this pilot may contact. Never widened by configuration.
const PILOT_FEEDS: [(i64, &str); 2] = [
    (
        80,
        "https://boards-api.greenhouse.io/v1/boards/flexport/jobs?content=true",
    ),
    (63, "https://api.lever.co/v0/postings/datalabusa?mode=json"),
];

#[derive(Deserialize, Clone)]
struct Employer {
    i: i64,
    platform: String,
    feed: String,
    sample: String,
    board: String,
    review: String,
    seconds: u64,
}
impl Employer {
    fn domain(&self) -> Result<String> {
        let u = Url::parse(if self.feed.is_empty() {
            &self.sample
        } else {
            &self.feed
        })?;
        ensure!(u.scheme() == "https");
        Ok(u.host_str().context("host")?.to_lowercase())
    }
}
#[derive(Serialize, Debug, Default)]
struct Job {
    posting_id: String,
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
                    posting_id: j["id"].as_u64().context("id")?.to_string(),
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
                    posting_id: opt(&j["id"]).context("id")?,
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
    gate: &DefaultDirectRateLimiter,
    policy: RetryPolicy,
) -> Result<Response> {
    let refused = |message| Refused { status: 0, message };
    let mut last = String::new();
    for n in 0..policy.attempts {
        gate.until_ready().await;
        match t.fetch(url, body).await {
            Ok(r)
                if [502, 503, 504].contains(&r.status)
                    && !r.headers.contains_key("retry-after") =>
            {
                warn!(status = r.status, i = e.i, attempt = n + 1, "transient");
                last = format!("HTTP {}", r.status);
            }
            Ok(r) => return Ok(r),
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
    gate: &DefaultDirectRateLimiter,
    policy: RetryPolicy,
) -> Result<Value> {
    ensure!(
        PILOT_FEEDS.contains(&(e.i, e.feed.as_str())),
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

type Gates = HashMap<String, Arc<DefaultDirectRateLimiter>>;
fn gate(period: Duration) -> Arc<DefaultDirectRateLimiter> {
    Arc::new(RateLimiter::direct(
        Quota::with_period(period).expect("nonzero period"),
    ))
}
/// One gate per hostname, using the strictest interval among its employers.
fn build_gates(cfg: &[Employer]) -> Result<Gates> {
    let mut periods = HashMap::<String, u64>::new();
    for e in cfg {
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
    gate: &DefaultDirectRateLimiter,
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
    let data = if e.feed.is_empty() && boards::supported(e) {
        boards::collect(t, e, gate, policy, known).await?
    } else if e.feed.is_empty() {
        gate.until_ready().await;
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
    match commit(pool, &key, &s).await? {
        Outcome::Committed => {
            info!(i = e.i, "committed");
            Ok(())
        }
        Outcome::Quarantined(why) => bail!("employer {}: snapshot quarantined: {why}", e.i),
    }
}
/// Collect the given employers, at most three at a time.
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
    let tasks = cfg.iter().map(|e| async move {
        let result = match e.domain().ok().and_then(|h| gates.get(&h)) {
            Some(g) => collect(pool, t, e, g, run, policy, known).await,
            None => Err(anyhow::anyhow!("employer {}: no rate gate for host", e.i)),
        };
        result.err().map(|err| {
            error!(i = e.i, error = %format!("{err:#}"), "collection failed");
            (e.i, format!("{err:#}"))
        })
    });
    let mut failures: Vec<(i64, String)> = stream::iter(tasks)
        .buffer_unordered(3)
        .filter_map(|x| async move { x })
        .collect()
        .await;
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
    let rows = sqlx::query_as(
        "SELECT i,pid FROM jobs WHERE description<>'' AND status IN ('listed','missing')",
    )
    .fetch_all(&pool)
    .await?;
    pool.close().await;
    Ok(rows.into_iter().collect())
}

// ---------------------------------------------------------------- entry point

fn validate_config(cfg: &[Employer], original: &[Employer]) -> Result<()> {
    let ids: HashSet<i64> = cfg.iter().map(|c| c.i).collect();
    ensure!(
        ids.len() == 23
            && cfg.len() == 23
            && cfg.iter().all(|e| e.seconds >= 3
                && original.iter().any(|o| o.i == e.i
                    && o.platform == e.platform
                    && o.feed == e.feed
                    && o.board == e.board
                    && o.sample == e.sample)),
        "pilot scope or route changed"
    );
    Ok(())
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
    let cfg: Vec<Employer> = serde_json::from_slice(&std::fs::read("employers.json")?)?;
    let original: Vec<Employer> = serde_json::from_str(include_str!("../employers.json"))?;
    validate_config(&cfg, &original)?;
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
        "collect RUN_ID [--boards] [--browser], replay or ingest RUN_ID"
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
        let chosen: Vec<&Employer> = cfg
            .iter()
            .filter(|e| {
                !e.feed.is_empty()
                    || flag(if boards::supported(e) {
                        "--boards"
                    } else {
                        "--browser"
                    })
            })
            .collect();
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
        sync::{
            atomic::{AtomicUsize, Ordering},
            Mutex,
        },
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
        assert!(
            Greenhouse::parse(&json!({"jobs":[{"id":"12","title":"x"}],"meta":{"total":1}}))
                .is_err()
        );
        assert!(Lever::parse(&json!({"jobs":[]})).is_err());
        assert!(Lever::parse(&json!([{"text":"no id"}])).is_err());
        assert!(normalize(80, "Workday", &json!({}), "t").is_err());
        let empty = normalize(63, "Lever", &json!([]), "2026-12-13T00:00:00Z");
        assert!(format!("{:#}", empty.unwrap_err()).contains("empty feed"));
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
        let gates = build_gates(&cfg).unwrap();
        let hosts: HashSet<String> = cfg.iter().map(|e| e.domain().unwrap()).collect();
        assert_eq!(
            gates.len(),
            hosts.len(),
            "exactly one gate per configured host"
        );
        let host = |i: i64| cfg.iter().find(|e| e.i == i).unwrap().domain().unwrap();
        assert_ne!(host(80), host(63));
        // Two synthetic tenants on the same host get the same limiter, using the stricter interval.
        cfg[0].sample = "https://shared.example.invalid/a".into();
        cfg[1].sample = "https://shared.example.invalid/b".into();
        cfg[1].seconds = 9;
        let gates = build_gates(&cfg).unwrap();
        assert_eq!(
            gates.len(),
            cfg.iter()
                .map(|e| e.domain().unwrap())
                .collect::<HashSet<_>>()
                .len()
        );
        let g = &gates["shared.example.invalid"];
        assert!(g.check().is_ok());
        assert!(
            g.check().is_err(),
            "second request inside the interval must wait"
        );
        // Timing: one shared gate serializes both tenants.
        let shared = gate(Duration::from_millis(150));
        let start = Instant::now();
        let (a, b) = (shared.clone(), shared.clone());
        tokio::join!(async { a.until_ready().await }, async {
            b.until_ready().await
        });
        shared.until_ready().await;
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
        let gates: Gates = cfg
            .iter()
            .map(|e| (e.domain().unwrap(), gate(Duration::from_millis(1))))
            .collect();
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
        let orig = pilot();
        assert!(validate_config(&orig, &orig).is_ok());
        let mut expanded = orig.clone();
        expanded.push(Employer {
            i: 999,
            ..orig[0].clone()
        });
        assert!(validate_config(&expanded, &orig).is_err());
        let mut fast = orig.clone();
        fast[0].seconds = 2;
        assert!(validate_config(&fast, &orig).is_err());
        let mut rerouted = orig.clone();
        rerouted[0].sample = "https://other.example.invalid/x".into();
        assert!(validate_config(&rerouted, &orig).is_err());
        let mut reboarded = orig.clone();
        reboarded[0].board = "https://other.example.invalid/x".into();
        assert!(validate_config(&reboarded, &orig).is_err());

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
