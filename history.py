"""Shared, transactional history writer. Use Python >=3.11."""
import json, re, sqlite3, sys, hashlib, os
from pathlib import Path
from datetime import datetime,timezone,timedelta,date
from html.parser import HTMLParser
from legacy import feed,clock
from urllib.parse import urlsplit

def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))
def validate_config(items):
    allowed={2,13,25,26,30,34,68,74,80,81,89,18,8,31,38,66,67,82,85,14,27,63,61}
    feeds={80:'https://boards-api.greenhouse.io/v1/boards/flexport/jobs?content=true',63:'https://api.lever.co/v0/postings/datalabusa?mode=json'}
    if len(items)!=len(allowed) or {c['i'] for c in items}!=allowed:
        raise ValueError('Expected the fixed 23-employer test cohort')
    for c in items:
        if c['feed']!=feeds.get(c['i'],'') or c['seconds']<3 or not c['sample'].startswith('https://'):
            raise ValueError('Unexpected route or request interval')
    return {c['i']:c for c in items}
cfg=validate_config(read("employers.json"))
def now():
    return datetime.now(timezone.utc).isoformat()
def db(path=None):
    d=sqlite3.connect(path or os.getenv("SCOUT_DB","history.sqlite"),timeout=30)
    d.row_factory=sqlite3.Row
    d.executescript("""
    CREATE TABLE IF NOT EXISTS candidates(i INTEGER,url TEXT,first_seen TEXT,last_seen TEXT,event TEXT,PRIMARY KEY(i,url));
    CREATE TABLE IF NOT EXISTS board_scans(i INTEGER,observed TEXT,status TEXT,declared_total INTEGER,pages_visited INTEGER,
    key_count INTEGER,posting_keys TEXT,page_signatures TEXT,PRIMARY KEY(i,observed));
    CREATE TABLE IF NOT EXISTS runs(i INTEGER, observed TEXT, scope TEXT, count INTEGER,PRIMARY KEY(i,observed));
    CREATE TABLE IF NOT EXISTS jobs(i INTEGER,pid TEXT,group_id TEXT,req TEXT,company TEXT,title TEXT,location TEXT,
    us INTEGER,description TEXT,detail TEXT,apply TEXT,original TEXT,updated TEXT,date_label TEXT,
    first_seen TEXT,last_seen TEXT,status TEXT,event TEXT,reliability TEXT,review TEXT,digest TEXT,misses INTEGER,
    PRIMARY KEY(i,pid));
    CREATE INDEX IF NOT EXISTS by_req ON jobs(i,group_id);
    CREATE TABLE IF NOT EXISTS events(i INTEGER,pid TEXT,observed TEXT,event TEXT,version TEXT,
    PRIMARY KEY(i,pid,observed));
    CREATE VIEW IF NOT EXISTS active_us AS SELECT * FROM jobs WHERE us=1 AND status='listed' AND review='';
    CREATE VIEW IF NOT EXISTS vacancies AS SELECT i,group_id,min(first_seen) first_seen,max(last_seen) last_seen,
    count(*) postings,group_concat(distinct location) locations FROM active_us GROUP BY i,group_id;
    """)
    return d

class Body(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts=[]
    def handle_data(self,data):
        self.parts.append(data)
    def handle_starttag(self,tag,attrs):
        if tag in ('p','br','li','div','h1','h2','h3','h4','tr'):self.parts.append('\n')

def plain(raw):
    p=Body()
    p.feed(raw or '')
    p.close()
    return '\n'.join(' '.join(x.split()) for x in ''.join(p.parts).splitlines() if x.strip())

def old_adapter(s):
    i=s['i']
    v=s['obj']
    rows=feed(cfg[i]['platform'],v,clock(s['time']))
    if i==80 and v['meta']['total']!=len(rows):raise ValueError("partial Greenhouse response")
    if i==63:
        for r,x in zip(rows,v):
            if x.get('salaryDescriptionPlain'):r['description']+='\n'+x['salaryDescriptionPlain']
    return dict(i=i,time=s['time'],jobs=rows)

def compact(s):
    return re.sub('[^a-z0-9]','',s.lower())
def browser_job(s):
    i=s['i']
    c=cfg[i]
    t=' '.join(s['text'].split())
    key=c['identifier']
    if (len(t)<850 or compact(c['title']) not in compact(t) or
        key.lower() not in (t+' '+s['url']).lower() or
        urlsplit(s['url']).hostname!=urlsplit(c['sample']).hostname or
        re.search(r'job is no longer available|position has been filled|access denied|verify you are human',t,re.I)):
        raise ValueError(f'{i} sample mismatch, blocked or closed')
    urls=[u for a,u in s['links'] if u.startswith('https://') and 'apply' in a.lower()]
    urls+=re.findall(r'/url: (https://\S+mode=apply\S*)',t)
    label=re.search(r'(?:Posting Date|Posted Date|Date Posted|Opening Date|Open Date|Advertised|Posted(?: on)?)[:" ]*(?:- generic ")?(?:\w+day, )?(?:\d+ Days Ago|\d{2}/\d{2}/\d{4}|\d{1,2}-\w{3}-\d{4}|\w{3,9} \d{1,2}, \d{4})(?:[, ]*(?:at )?\d+:\d+(?::\d+)? [AP]M)?',t,re.I)
    # Never promote unzoned labels, relative dates or open dates to exact times.
    req=None if i in (2,26,31,61,38,82,25) else key
    return dict(posting_id=key if i!=31 else '10629',title=c['title'],company=c['company'],
        location=c['location'],explicit_us=i!=89,requisition=req,description=s['text'],
        detail=s['url'],apply=urls[0] if urls else None,date_label=label[0] if label else None)
def strict(row,end):
    t=clock(row['original'])
    return bool(t and row['us'] and not row['review'] and row['status']=='listed'
        and end-timedelta(hours=24)<t<=end)
def classify(orig,event):
    if event=='modified':return 'Updated existing vacancy'
    if clock(orig):return 'Verified original posting timestamp'
    if orig:return 'Verified original posting date only'
    if event=='new':return 'Newly observed since previous successful collection'
    return 'Posting date unknown'
def original(s,end):
    if not s:return None
    t=clock(s)
    if t and t<=end:return t.isoformat()
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}',s):
        try:
            if date.fromisoformat(s)<=end.date():return s
        except ValueError:pass
    return None

def valid_candidate_url(c,link):
    if not isinstance(link,str) or not link.startswith('https://'):return False
    sp=urlsplit(link)
    if sp.hostname!=urlsplit(c['board']).hostname:return False
    plat=c['platform']
    if plat=='Oracle Recruiting Cloud':
        return bool(re.search(r'/(?:job|jobs/preview)/[A-Za-z0-9_-]+',sp.path))
    if plat=='iCIMS':
        low=sp.path.lower()
        if any(bad in low for bad in ('/login','/referral','/candidate','/reminder','/search')):return False
        return bool(re.search(r'/jobs/\d+(?:/[^/?#]+/job/?$|/?$)',sp.path))
    return '/job/' in sp.path

def apply_batch(d,s):
    i=s['i']
    c=cfg[i]
    end=clock(s['time'])
    if not end:raise ValueError('invalid observation')
    stamp=end.isoformat()
    full=bool(c['feed'])
    rows=s['jobs'] if full else [browser_job(s)]
    if not rows:raise ValueError('empty response held')
    with d:
        d.execute("BEGIN IMMEDIATE")
        if d.execute("select 1 from runs where i=? and observed=?",(i,stamp)).fetchone():return
        prev=d.execute("select max(observed) from runs where i=?",(i,)).fetchone()[0]
        if prev and stamp<=prev:raise ValueError('out of order')
        old={x['pid']:dict(x) for x in d.execute("select * from jobs where i=?",(i,))}
        pages=s.get('pages',[])
        if pages:
            prior_links={r[0] for r in d.execute('select url from candidates where i=?',(i,))}
            for link in set(sum(pages,[])):
                if not valid_candidate_url(c,link):raise ValueError('unexpected listing URL')
                event='existing' if link in prior_links else 'new link' if prior_links else 'baseline link'
                d.execute("insert into candidates values(?,?,?,?,?) on conflict(i,url) do update set first_seen=coalesce(candidates.first_seen,excluded.first_seen),last_seen=excluded.last_seen,event=excluded.event",(i,link,stamp,stamp,event))
        disc=s.get('discovery')
        if disc:
            sigs=disc.get('page_signatures') or []
            if len(sigs)!=len(set(sigs)):raise ValueError('duplicate page signature in discovery')
            keys=disc.get('posting_keys') or []
            d.execute("insert or replace into board_scans values(?,?,?,?,?,?,?,?)",
                (i,stamp,disc.get('source_status') or 'partial_board_sample',disc.get('declared_total'),
                 len(pages),len(keys),json.dumps(keys),json.dumps(sigs)))
        seen=set()
        groups={x['group_id'] for x in old.values()}
        for x in rows:
            pid=x['posting_id']
            if not pid or pid=='None' or pid in seen or not x['title'] or not (x['detail'] or '').startswith('https://'):
                raise ValueError('invalid or duplicate posting')
            seen.add(pid)
            prior=old.get(pid)
            req=x.get('requisition') or None
            group='req:'+str(req) if req else 'post:'+pid
            desc=plain(x['description']) if full else x['description']
            orig=original(x.get('first_published'),end) if i==80 else None
            updated=clock(x.get('updated'))
            if updated and updated>end:updated=None
            company=x['company'] or c['company']
            link=x.get('apply')
            if i==80 and pid=='8009198' and x['detail']==c['sample']:link=x['detail']
            review=c['review']
            if i==80 and company.lower()!='flexport':review='Review board identity'
            if prior and prior['original'] and orig!=prior['original']:
                review='Original date changed or disappeared'
            fields=[i,pid,group,req,company,x['title'],x['location'],int(x['explicit_us']),desc,x['detail'],link,orig,
                    updated.isoformat() if updated else None,x.get('date_label')]
            # Exclude relative time labels and volatile browser page chrome from content comparison.
            signature=fields[:]
            if not full:
                signature[8]=re.sub(r'Posted (?:Today|Yesterday|\d+\+? Days Ago)','',desc,flags=re.I)
                signature[13]=None
            digest=hashlib.sha256(json.dumps(signature).encode()).hexdigest()
            if not prev:event='baseline'
            elif not prior:event='potential repost' if group in groups else 'new'
            elif prior['status']=='removed':event='potential repost'
            elif prior['digest']!=digest:event='modified'
            else:event='existing'
            if event=='potential repost' and orig:review='Recheck publication after return'
            if prior and prior['review'] and full:review=prior['review']
            status='listed' if full else 'detail only'
            record=fields+[prior['first_seen'] if prior else stamp,stamp,status,event,classify(orig,event),review,digest,0]
            d.execute('insert or replace into jobs values ('+','.join('?'*len(record))+')',record)
            d.execute("insert into events values(?,?,?,?,?)",(i,pid,stamp,event,json.dumps(fields) if event!='existing' else None))
        if full:
            current={k for k,v in old.items() if v['status']!='removed'}
            if len(current)>=10 and len(current-seen)>len(current)*0.30:
                raise ValueError('over 30 percent missing, investigate before advancing')
            for pid in old.keys()-seen:
                p=old[pid]
                if p['status']=='removed':continue
                state='removed' if p['misses'] else 'missing'
                d.execute('update jobs set status=?,event=?,misses=misses+1 where i=? and pid=?',(state,state,i,pid))
                d.execute("insert into events values(?,?,?,?,NULL)",(i,pid,stamp,state))
        d.execute("insert into runs values(?,?,?,?)",(i,stamp,'board' if full else 'detail',len(rows)))

def replay(d):
    f=read('first.json')
    e=read('evidence.json')
    for x in f:apply_batch(d,old_adapter(x))
    for r in e['proof']['repeat']:
        if r['identical']:apply_batch(d,old_adapter(dict(next(x for x in f if x['i']==r['i']),time=r['time'])))
    for x in e['samples']:apply_batch(d,x)
    with d:
        for link in e['proof']['page1']+e['proof']['page2']:
            d.execute("insert or ignore into candidates values(13,?,NULL,NULL,'baseline link')",(link,))
if __name__=='__main__':
    d=db()
    if sys.argv[1]=='stdin':
        # Exit 3 marks an invalid snapshot (the Rust bridge quarantines it).
        # Other failures, such as a locked database, exit 1 and stay pending.
        try:apply_batch(d,json.load(sys.stdin))
        except (ValueError,KeyError,TypeError) as ex:
            print(f'rejected: {type(ex).__name__}: {ex}',file=sys.stderr)
            raise SystemExit(3)
    elif sys.argv[1]=='replay':replay(d)
    elif sys.argv[1]=='strict':
        end=datetime.fromisoformat(sys.argv[2]) if len(sys.argv)>2 else datetime.now(timezone.utc)
        if not end.tzinfo:raise ValueError('supply timezone')
        used=set()
        for r in d.execute('select * from active_us order by original desc'):
            if strict(r,end) and (r['i'],r['group_id']) not in used:
                print(json.dumps(dict(r)));used.add((r['i'],r['group_id']))
    else:raise SystemExit('replay | stdin | strict [ISO end]')
