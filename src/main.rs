use anyhow::{ensure,Result,Context,bail};
use serde::{Serialize,Deserialize};
use serde_json::{json,Value};
use governor::{Quota,RateLimiter,DefaultDirectRateLimiter};
use futures::{stream,StreamExt};
use std::{sync::Arc,time::Duration,collections::HashMap,env,process::Stdio};
use tokio::{process::Command, time::sleep,io::AsyncWriteExt};
use reqwest::{Client,Url};
use sqlx::SqlitePool;
use tracing::{warn,info,error};

#[derive(Deserialize)]
struct Employer { i:i64,platform:String,feed:String,sample:String,seconds:u64 }
impl Employer {
    fn domain(&self)->Result<String>{
        let u=Url::parse(if self.feed.is_empty(){&self.sample}else{&self.feed})?;
        ensure!(u.scheme()=="https");
        Ok(u.host_str().context("host")?.to_lowercase())
    }
}
#[derive(Serialize)]
struct Job {
    posting_id:String,title:String,company:Option<String>,location:String,explicit_us:bool,
    requisition:Option<String>,description:String,detail:String,apply:Option<String>,
    first_published:Option<String>,updated:Option<String>
}
fn opt(v:&Value)->Option<String>{v.as_str().map(str::to_owned)}
fn val(v:&Value)->String{opt(v).unwrap_or_default()}
trait Adapter {fn parse(v:&Value)->Result<Vec<Job>>;}
struct Greenhouse;
impl Adapter for Greenhouse{
 fn parse(v:&Value)->Result<Vec<Job>>{
    let items=v["jobs"].as_array().context("jobs")?;
    ensure!(v["meta"]["total"].as_u64()==Some(items.len() as u64),"partial board");
    items.iter().map(|j|{
        let location=val(&j["location"]["name"]);
        let lower=location.to_lowercase();
        let description=html_escape::decode_html_entities(j["content"].as_str().unwrap_or("")).into_owned();
        if scraper::Html::parse_fragment(&description).root_element().text().all(|s|s.trim().is_empty()){
            warn!("empty description");
        }
        Ok(Job{posting_id:j["id"].as_u64().context("id")?.to_string(),title:val(&j["title"]),
        company:opt(&j["company_name"]),explicit_us:lower.contains("united states")||lower.contains("u.s. remote"),
        location,requisition:opt(&j["requisition_id"]),description,detail:val(&j["absolute_url"]),
        apply:None,first_published:opt(&j["first_published"]),updated:opt(&j["updated_at"])})
    }).collect()
 }
}
struct Lever;
impl Adapter for Lever{
 fn parse(v:&Value)->Result<Vec<Job>>{
    v.as_array().context("postings")?.iter().map(|j|{
        let mut parts=vec![val(&j["descriptionPlain"])];
        for x in j["lists"].as_array().into_iter().flatten(){
            parts.push(format!("{}\n{}",val(&x["text"]),val(&x["content"])));
        }
        parts.extend([val(&j["additionalPlain"]),val(&j["salaryDescriptionPlain"])]);
        parts.retain(|s|!s.is_empty());
        Ok(Job{posting_id:opt(&j["id"]).context("id")?,title:val(&j["text"]),company:None,
        location:val(&j["categories"]["location"]),explicit_us:val(&j["country"]).eq_ignore_ascii_case("us"),
        requisition:None,description:parts.join("\n"),detail:val(&j["hostedUrl"]),apply:opt(&j["applyUrl"]),
        first_published:None,updated:None})
    }).collect()
 }
}
fn normalize(i:i64,platform:&str,v:&Value,time:&str)->Result<Value>{
    let jobs=match platform{
        "Greenhouse"=>Greenhouse::parse(v)?,
        "Lever"=>Lever::parse(v)?,
        _=>bail!("unsupported feed")
    };
    ensure!(!jobs.is_empty(),"empty feed held for review");
    Ok(json!({"i":i,"time":time,"jobs":jobs}))
}
async fn get(client:&Client,e:&Employer,gate:&DefaultDirectRateLimiter)->Result<Value>{
    ensure!(matches!((e.i,e.feed.as_str()),
        (80,"https://boards-api.greenhouse.io/v1/boards/flexport/jobs?content=true") |
        (63,"https://api.lever.co/v0/postings/datalabusa?mode=json")),"outside pilot feed allowlist");
    for n in 0..3u32 {
        gate.until_ready().await;
        match client.get(&e.feed).send().await {
            Ok(r) if r.status().as_u16()==200=>{
                ensure!(!r.headers().contains_key("link"),"check pagination");
                return Ok(r.json().await?)
            },
            Ok(r) if [502,503,504].contains(&r.status().as_u16()) && !r.headers().contains_key("retry-after")=>warn!(status=%r.status(),i=e.i,"transient"),
            Ok(r)=>bail!("HTTP {} stopped",r.status()),
            Err(x) if x.is_timeout()||x.is_connect()=>warn!(error=%x,i=e.i,"transport"),
            Err(x)=>return Err(x.into())
        }
        if n<2{sleep(Duration::from_secs(4<<n)).await}
    }
    bail!("retry limit")
}
fn python()->Command{
    let mut cmd=Command::new(env::var("PYTHON").unwrap_or_else(|_|"python".into()));
    cmd.env("PYTHONUTF8","1").kill_on_drop(true);cmd
}
async fn commit(pool:&SqlitePool,key:&str,payload:&str)->Result<()>{
    let mut p=python().args(["history.py","stdin"]).stdin(Stdio::piped()).spawn()?;
    let mut writer=p.stdin.take().context("stdin")?;
    writer.write_all(payload.as_bytes()).await?;
    drop(writer);
    ensure!(p.wait().await?.success(),"history rejected snapshot");
    sqlx::query("UPDATE queue SET done=1,payload='' WHERE k=?").bind(key).execute(pool).await?;
    Ok(())
}
async fn collect(pool:&SqlitePool,client:&Client,e:&Employer,gate:&DefaultDirectRateLimiter,run:&str)->Result<()>{
    let key=format!("{run}/{}",e.i);
    if sqlx::query_scalar::<_,i64>("SELECT done FROM queue WHERE k=?").bind(&key).fetch_optional(pool).await?.is_some(){return Ok(())}
    let data=if e.feed.is_empty(){
        gate.until_ready().await;
        let out=python().arg("browser.py").arg(e.i.to_string()).output().await?;
        ensure!(out.status.success(),"browser failed: {}",String::from_utf8_lossy(&out.stderr));
        serde_json::from_slice::<Value>(&out.stdout)?
    }else{
        let v=get(client,e,gate).await?;
        normalize(e.i,&e.platform,&v,&chrono::Utc::now().to_rfc3339())?
    };
    let s=data.to_string();
    sqlx::query("INSERT INTO queue VALUES (?,?,0)").bind(&key).bind(&s).execute(pool).await?;
    commit(pool,&key,&s).await?;
    info!(i=e.i,"committed"); Ok(())
}
#[tokio::main]
async fn main()->Result<()>{
    tracing_subscriber::fmt().json().with_writer(std::io::stderr).init();
    let args:Vec<String>=env::args().collect();
    let cfg:Vec<Employer>=serde_json::from_slice(&std::fs::read("employers.json")?)?;
    let original:Vec<Employer>=serde_json::from_str(include_str!("../employers.json"))?;
    let ids:std::collections::HashSet<i64>=cfg.iter().map(|c|c.i).collect();
    ensure!(ids.len()==23 && cfg.len()==23 && cfg.iter().all(|e| e.seconds>=3 && original.iter().any(|o|
        o.i==e.i && o.platform==e.platform && o.feed==e.feed && o.sample==e.sample)), "pilot scope or route changed");
    if args.get(1).map(String::as_str)==Some("replay"){
        let data:Vec<Value>=serde_json::from_slice(&std::fs::read("first.json")?)?;
        for v in data {
            let i=v["i"].as_i64().context("id")?;
            let e=cfg.iter().find(|x|x.i==i).context("unknown")?;
            println!("{}",normalize(i,&e.platform,&v["obj"],&val(&v["time"]))?);
        }
        return Ok(())
    }
    let ingest=args.get(1).map(String::as_str)==Some("ingest");
    ensure!(ingest || args.get(1).map(String::as_str)==Some("collect"),"collect RUN_ID [--browser], replay or ingest RUN_ID");
    ensure!(!ingest || (env::var_os("SCOUT_DB").is_some() && env::var_os("SCOUT_QUEUE").is_some()),"ingest requires isolated paths");
    let run=args.get(2).context("unique run id")?;
    ensure!(!run.is_empty() && run.chars().all(|x|x.is_ascii_alphanumeric()||x=='-'||x=='_'),"invalid run ID");
    let filename=env::var("SCOUT_QUEUE").unwrap_or_else(|_|"checkpoints.db".to_owned());
    let opts=sqlx::sqlite::SqliteConnectOptions::new().filename(filename).create_if_missing(true)
        .busy_timeout(Duration::from_secs(30));
    let pool=sqlx::sqlite::SqlitePoolOptions::new().max_connections(1).connect_with(opts).await?;
    sqlx::query("CREATE TABLE IF NOT EXISTS binding(id INTEGER PRIMARY KEY,history TEXT)").execute(&pool).await?;
    let history=std::env::current_dir()?.join(env::var("SCOUT_DB").unwrap_or_else(|_|"history.sqlite".to_owned()));
    let path=history.to_string_lossy().to_string();
    sqlx::query("INSERT OR IGNORE INTO binding VALUES(1,?)").bind(&path).execute(&pool).await?;
    let stored:String=sqlx::query_scalar("SELECT history FROM binding WHERE id=1").fetch_one(&pool).await?;
    ensure!(stored==path,"wrong history database for checkpoint queue");
    sqlx::query("CREATE TABLE IF NOT EXISTS queue(k TEXT PRIMARY KEY,payload TEXT,done INTEGER)").execute(&pool).await?;
    for (k,s) in sqlx::query_as::<_,(String,String)>("SELECT k,payload FROM queue WHERE done=0 ORDER BY rowid").fetch_all(&pool).await?{
        commit(&pool,&k,&s).await?;
    }
    if ingest {
        let captures:Vec<Value>=serde_json::from_slice(&std::fs::read("first.json")?)?;
        for v in captures {
            let i=v["i"].as_i64().context("id")?;
            let e=cfg.iter().find(|e|e.i==i).context("employer")?;
            let payload=normalize(i,&e.platform,&v["obj"],&val(&v["time"]))?.to_string();
            let k=format!("{run}/{i}");
            let insert=sqlx::query("INSERT OR IGNORE INTO queue VALUES(?,?,0)").bind(&k).bind(&payload).execute(&pool).await?;
            if insert.rows_affected()==1 {commit(&pool,&k,&payload).await?;}
        }
        return Ok(())
    }
    let client=Client::builder().user_agent("PilotJobScout/0.1").redirect(reqwest::redirect::Policy::none())
        .pool_max_idle_per_host(2).timeout(Duration::from_secs(40)).build()?;
    let mut periods=HashMap::<String,u64>::new();
    for e in &cfg{
        let n=periods.entry(e.domain()?).or_insert(3);
        *n=(*n).max(e.seconds);
    }
    let gates:HashMap<_,_>=periods.into_iter().map(|(h,n)|(h,Arc::new(RateLimiter::direct(Quota::with_period(Duration::from_secs(n)).unwrap())))).collect();
    let tasks=cfg.iter().filter(|e|!e.feed.is_empty()||args.iter().any(|x|x=="--browser")).map(|e|{
        let gate=Arc::clone(&gates[&e.domain().expect("previously validated host")]);
        let (db,c)=(&pool,&client);
        async move {
            if let Err(err)=collect(db,c,e,gate.as_ref(),run).await{error!(i=e.i,error=%err,"collection failed");1}else{0}
        }
    });
    let failures:i32=stream::iter(tasks).buffer_unordered(3).collect::<Vec<_>>().await.into_iter().sum();
    ensure!(failures==0,"{failures} failures");Ok(())
}
#[cfg(test)]
mod tests{
 use super::*;
 #[test] fn captured_counts_and_clocks(){
    let fixtures:Vec<Value>=serde_json::from_str(include_str!("../first.json")).unwrap();
    assert_eq!(fixtures.len(),2);
    for v in fixtures {
        let i=v["i"].as_i64().unwrap();
        let jobs=match i {80=>Greenhouse::parse(&v["obj"]),63=>Lever::parse(&v["obj"]),_=>panic!("unexpected feed")}.unwrap();
        assert_eq!(jobs.len(),if i==80 {227}else{14});
        assert_eq!(jobs.iter().filter(|j|j.explicit_us).count(),if i==80 {103}else{14});
        assert!(jobs.iter().all(|j| !j.description.is_empty() && j.detail.starts_with("https://")));
        assert!(jobs.iter().all(|j| j.first_published.is_some()==(i==80)));
    }
 }
 #[test] fn incomplete(){assert!(Greenhouse::parse(&json!({"jobs":[],"meta":{"total":2}})).is_err())}
 #[test] fn creation_is_not_publication(){
    let j=Lever::parse(&json!([{"id":"abc","createdAt":123}])).unwrap();
    assert!(j[0].first_published.is_none())
 }
}
