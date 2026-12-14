"""Shared, transactional history writer. Use Python >=3.11."""
import json, re, sqlite3, sys, hashlib, os
from pathlib import Path
from datetime import datetime,timezone,timedelta,date
from itertools import islice
from html.parser import HTMLParser
from legacy import feed,clock
from identity import clean_url,identify
from rules import eastern,geography,hiring,infer,learn,publication,recent,CLASSES
from urllib.parse import urlsplit

def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))
STATUS=('Full board supported','Partial retrieval supported','Manual review required','Restricted access',
    'Unsupported platform','Recruitment portal unresolved')
def validate_config(items):
    """employers.json is the one list of employers. Rust also refuses a file that differs from its compiled copy."""
    if [c['i'] for c in items]!=list(range(100)):raise ValueError('Expected the fixed 100 pilot employers in order')
    for c in items:
        urls=[c[k] for k in ('board','feed','sample','sitemap') if c.get(k)]
        hosts={urlsplit(u).hostname for u in urls if u!=c['feed']}
        if (c['seconds']<3 or c['status'] not in STATUS or any(urlsplit(u).scheme!='https' for u in urls)
                or c['feed'] and urlsplit(c['feed']).hostname not in ('boards-api.greenhouse.io','api.lever.co')):
            raise ValueError(f"Unexpected route, status or request interval for employer {c['i']}")
        if c['status']==STATUS[0] and not (c['feed'] or c['board']) or c['status']==STATUS[1] and not (c['board'] or c['sample']):
            raise ValueError(f"Employer {c['i']} has no source for its status")
    return {c['i']:c for c in items}
cfg=validate_config(read("employers.json"))
places={}
for x in read('locations.json'):
    if not x['evidence'].startswith('https://') or x['i'] not in cfg:raise ValueError('location without evidence')
    places.setdefault(x['i'],[]).append(x)
# Columns added after the first release, in the order they are appended to older databases.
ADDED=('employment','arrangement','entity','relation','geo','geo_evidence','dates','date_class INTEGER','posted_day',
    'posted_clock','date_basis','confidence','date_note','official_id','id_source','id_confidence','department')
def now():
    return datetime.now(timezone.utc).isoformat()
def db(path=None):
    path=path or os.getenv("SCOUT_DB")
    if not path:raise SystemExit("Set SCOUT_DB. The bundled history.sqlite is a fixed baseline.")
    d=sqlite3.connect(path,timeout=30)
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
    CREATE TABLE IF NOT EXISTS shortlist(i INTEGER,group_id TEXT,title TEXT,pid TEXT,at TEXT,PRIMARY KEY(i,group_id,title));
    CREATE VIEW IF NOT EXISTS active_us AS SELECT * FROM jobs WHERE us=1 AND status='listed' AND review='';
    CREATE VIEW IF NOT EXISTS vacancies AS SELECT i,group_id,min(first_seen) first_seen,max(last_seen) last_seen,
    count(*) postings,group_concat(distinct location) locations FROM active_us GROUP BY i,group_id;
    """)
    columns=lambda:{r[1] for r in d.execute('pragma table_info(jobs)')}
    if ADDED[-1] not in columns():
        with d:
            d.execute('BEGIN IMMEDIATE')
            for name in ADDED:
                if name.split()[0] not in columns():d.execute('alter table jobs add column '+(name if ' ' in name else name+' TEXT'))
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
        location=c['location'],explicit_us=i!=89 or None,requisition=req,description=s['text'],
        detail=s['url'],apply=urls[0] if urls else None,date_label=label[0] if label else None)
def strict(row,end):
    t=clock(row['original'])
    return bool(t and row['us'] and not row['review'] and row['status']=='listed'
        and end-timedelta(hours=24)<t<=end)
def classify(orig,event):
    if event=='potential repost':return 'Potential repost, original publication unverified'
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

# Field sent by the board scan, column that keeps it when the scan did not read it.
KEPT=dict(location='location',requisition='req',apply='apply',date_label='date_label',department='department',
    employment_type='employment',work_arrangement='arrangement',entity='entity')

def stated_us(r):
    """The country answer the portal itself gave for a stored job, or None. `us` is our own conclusion."""
    if r['geo'] is None:return bool(r['us'])
    return r['geo'].startswith('US') if r['geo_evidence'].startswith('portal country field') else None

def locate(d,i):
    """Give unknown locations of one employer the country that its other jobs or its verified sites prove."""
    rows=d.execute("select location,detail,geo,geo_evidence from jobs where i=? and geo_evidence like 'portal country field%'",(i,))
    known,coded=learn([(r['location'],r['detail'],r['geo'].startswith('US')) for r in rows])
    for r in d.execute("select pid,location,detail from jobs where i=? and geo='Unknown'",(i,)).fetchall():
        geo,evidence=infer(r['location'],r['detail'],known,coded,places.get(i,()))
        if geo!='Unknown':d.execute('update jobs set geo=?,geo_evidence=?,us=? where i=? and pid=?',(geo,evidence,int(geo.startswith('US')),i,r['pid']))

def apply_batch(d,s):
    i=s['i']
    c=cfg[i]
    end=clock(s['time'])
    if not end:raise ValueError('invalid observation')
    stamp=end.isoformat()
    board=s.get('board')
    full=bool(c['feed'] or board)
    # A list the portal shows only in part adds jobs but is no evidence that one has gone.
    partial=bool(board and board.get('partial'))
    # A whole board is stored as partial only when its count is nearly right. boards.rs uses the same 5 percent.
    stated=board.get('declared_total') if partial and c['status']!=STATUS[1] else None
    if stated is not None and abs(stated-len(s['jobs']))*20>stated:raise ValueError('partial list from a full-board employer')
    rows=s['jobs'] if full else [browser_job(s)]
    # Only a portal that states a total of zero has an empty board.
    # A sitemap also names jobs of other units and pages not read yet. They are kept as links and not as jobs.
    links=board.get('links',[]) if board else []
    if not rows and not links and not (board and board.get('declared_total')==0):raise ValueError('empty response held')
    if board and not partial and board.get('declared_total') not in (None,len(rows)):raise ValueError('partial board')
    with d:
        d.execute("BEGIN IMMEDIATE")
        if d.execute("select 1 from runs where i=? and observed=?",(i,stamp)).fetchone():return
        last=d.execute("select max(observed) from runs where i=?",(i,)).fetchone()[0]
        if last and stamp<=last:raise ValueError('out of order')
        # A single-page probe is no baseline for a later whole-board scan.
        scope='partial' if partial else 'board' if full else 'detail'
        prev=d.execute("select max(observed) from runs where i=? and (scope='detail')=?",(i,scope=='detail')).fetchone()[0]
        old={x['pid']:dict(x) for x in d.execute("select * from jobs where i=?",(i,))}
        tracked={k:v for k,v in old.items() if not full or v['status']!='detail only'}
        if board:
            d.execute("insert into board_scans values(?,?,?,?,?,?,'[]','[]')",(i,stamp,
                'partial_list' if partial else 'complete_board_count_matched' if board.get('declared_total') is not None else 'complete_board_pages_matched',
                board.get('declared_total'),board.get('pages'),len(rows)))
            for url,state in links:
                d.execute('insert into candidates values(?1,?2,?3,?3,?4) on conflict(i,url) do update set last_seen=?3,event=?4,first_seen=coalesce(first_seen,?3)',(i,url,stamp,state))
        seen=set()
        # Without a page of its own a job keeps the address of its board.
        rows=[dict(x,detail=clean_url(x['detail']) or c['board'] or c['feed']) for x in rows]
        ids=identify(c,rows,old)
        batch={x['pid'] for x in ids}
        for x,who in zip(rows,ids):
            pid=who['pid']
            prior=old.get(pid)
            # A sitemap gives only the address of a job that was read before.
            if prior and not x['title']:x=dict(x,title=prior['title'])
            if not x['title'] or not x['detail'].startswith('https://'):raise ValueError('posting without a title or a secure address')
            if board and urlsplit(x['detail']).hostname!=urlsplit(c['board']).hostname:
                raise ValueError('posting outside the configured board')
            seen.add(pid)
            unread=bool(board and x.get('description') is None)
            if board and prior:
                x=dict(x,**{k:prior[col] for k,col in KEPT.items() if x.get(k) is None})
                if x.get('explicit_us') is None:x['explicit_us']=stated_us(prior)
            req=x.get('requisition') or None
            group='req:'+str(req) if req else 'post:'+pid
            if unread:desc=prior['description'] if prior else ''
            else:desc=plain(x['description']) if full else x['description']
            orig=original(x.get('first_published'),end) if i==80 else None
            updated=clock(x.get('updated'))
            if updated and updated>end:updated=None
            company=x['company'] or c['company']
            link=x.get('apply')
            if i==80 and pid=='8009198' and x['detail']==c['sample']:link=x['detail']
            entity=(x.get('entity') or '').strip() or None
            relation,review=hiring(c,entity)
            if i==80 and company.lower()!='flexport':review='Review board identity'
            if prior and prior['original'] and orig!=prior['original']:
                review='Original date changed or disappeared'
            # Greenhouse has no country field: its "no" only means that the text names no country.
            stated=x['explicit_us'] if c['platform']!='Greenhouse' else x['explicit_us'] or None
            geo,geo_evidence=geography(x['location'],stated,places.get(i,()))
            fields=[i,pid,group,req,company,x['title'],x['location'],int(geo.startswith('US')),desc,x['detail'],link,orig,
                    updated.isoformat() if updated else None,x.get('date_label')]
            # Exclude relative time labels and volatile browser page chrome from content comparison.
            signature=fields[:]
            # The source value, so that a better location rule does not look like an edited job.
            signature[7]=int(bool(x['explicit_us']))
            if not full:
                signature[8]=re.sub(r'Posted (?:Today|Yesterday|\d+\+? Days Ago)','',desc,flags=re.I)
                signature[13]=None
            digest=hashlib.sha256(json.dumps(signature).encode()).hexdigest()
            if not prev:event='baseline'
            elif pid not in tracked:
                # Several live jobs can share one requisition. It is a possible repost only when
                # the title repeats or a posting of that requisition has gone.
                same=[o for o in tracked.values() if o['group_id']==group]
                event='potential repost' if any(o['title']==x['title'] or o['pid'] not in batch for o in same) else 'new'
            elif prior['status']=='removed':event='potential repost'
            elif prior['digest']!=digest:
                # Reading a description for the first time completes the record. The job did not change.
                # The same holds when only an official number was added.
                completed=(board and not prior['description'] or who['linked']) and prior['title']==x['title']
                event='existing' if completed else 'modified'
            else:event='existing'
            if event=='potential repost' and orig:review='Recheck publication after return'
            # A hold from the configuration is decided again on each scan. Any other hold stays.
            if prior and prior['review'] and full and not (c['review'] and prior['review'].startswith(c['review'])):review=prior['review']
            status='listed' if full else 'detail only'
            dates=dict(x.get('dates') or ([['greenhouse.first_published',x['first_published']]] if orig else []))
            first=clock(prior['first_seen']) if prior else None
            def published(pairs):
                return publication(list(pairs.items()),end,first,'returned' if prior and prior['status']=='removed' else event,
                    prior['date_class'] if prior else None)
            # Dates read on an earlier scan still count, unless the portal has since given the job a new date.
            merged={**json.loads(prior['dates'] or '{}'),**dates} if prior else dates
            p=published(merged)
            if merged!=dates and 'contradictory' in p['date_note']:merged,p=dates,published(dates)
            record=fields+[prior['first_seen'] if prior else stamp,stamp,status,event,classify(orig,event),review,digest,0,
                x.get('employment_type'),x.get('work_arrangement'),entity,relation,geo,geo_evidence,json.dumps(merged),
                p['date_class'],p['posted_day'],p['posted_clock'],p['basis'],p['confidence'],p['date_note'],
                who['official_id'] or (prior['official_id'] if prior else None),who['id_source'],who['id_confidence'],x.get('department')]
            d.execute('insert or replace into jobs values ('+','.join('?'*len(record))+')',record)
            # The jobs row holds the current content, so the log keeps only what an event replaced.
            was=json.dumps(dict(previous=list(islice(prior.values(),len(fields))))) if prior and event not in ('existing','baseline') else None
            d.execute("insert into events values(?,?,?,?,?)",(i,pid,stamp,event,was))
        if full and not partial:
            current={k for k,v in tracked.items() if v['status']!='removed'}
            accepted=os.getenv('SCOUT_ACCEPT_LOSS')==str(i)
            if len(current)>=10 and len(current-seen)>len(current)*0.30 and not accepted:
                raise ValueError('over 30 percent missing, investigate before advancing')
            for pid in tracked.keys()-seen:
                p=old[pid]
                if p['status']=='removed':continue
                # Two misses minutes apart can be one outage, so removal also needs a day unseen.
                state='removed' if p['misses'] and end-clock(p['last_seen'])>=timedelta(hours=24) else 'missing'
                d.execute('update jobs set status=?,event=?,misses=misses+1 where i=? and pid=?',(state,state,i,pid))
                d.execute("insert into events values(?,?,?,?,NULL)",(i,pid,stamp,state))
        locate(d,i)
        d.execute("insert into runs values(?,?,?,?)",(i,stamp,scope,len(rows)))

def latest(d):
    return clock(d.execute("select max(observed) from runs where scope<>'detail'").fetchone()[0])
def recent_rows(d,end):
    """US postings published inside the calendar window, one per requisition and title."""
    used=set()
    for r in d.execute('select * from active_us order by posted_day desc,posted_clock desc,i,title'):
        key=(r['i'],r['group_id'],r['title'])
        if key not in used and recent(r,end):
            used.add(key)
            yield r
def update_shortlist(d,end):
    """Record each newly discovered recent job once (a recommendation is another table, in match.py), so that the next day's overlapping window does not list it again."""
    with d:
        for r in list(recent_rows(d,end)):
            # The group changes when a requisition ID turns up later. The internal ID does not.
            if d.execute('select 1 from shortlist where i=? and pid=? and title=?',(r['i'],r['pid'],r['title'])).fetchone():continue
            d.execute('insert or ignore into shortlist values(?,?,?,?,?)',(r['i'],r['group_id'],r['title'],r['pid'],end.isoformat()))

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
        # A locked or damaged database exits 1 and the batch stays pending.
        try:apply_batch(d,json.load(sys.stdin))
        except Exception as ex:
            if type(ex) in (sqlite3.OperationalError,sqlite3.DatabaseError):raise
            print(f'rejected: {type(ex).__name__}: {ex}',file=sys.stderr)
            raise SystemExit(3)
    elif sys.argv[1]=='replay':replay(d)
    elif sys.argv[1]=='locate':
        # Apply the current location rules to stored jobs without asking any portal.
        with d:
            for i in cfg:locate(d,i)
        print(dict(d.execute("select geo,count(*) from jobs where status='listed' group by geo").fetchall()))
    elif sys.argv[1] in ('recent','shortlist'):
        end=datetime.fromisoformat(sys.argv[2]) if len(sys.argv)>2 else latest(d)
        if not end or not end.tzinfo:raise ValueError('no board scan yet, or an end time without a zone')
        if sys.argv[1]=='shortlist':update_shortlist(d,end)
        else:
            for r in recent_rows(d,end):print(json.dumps(dict(r,evidence=CLASSES[r['date_class']])))
    elif sys.argv[1]=='strict':
        end=datetime.fromisoformat(sys.argv[2]) if len(sys.argv)>2 else datetime.now(timezone.utc)
        if not end.tzinfo:raise ValueError('supply timezone')
        used=set()
        for r in d.execute('select * from active_us order by original desc'):
            key=(r['i'],r['group_id'],r['title'])
            if strict(r,end) and key not in used:
                print(json.dumps(dict(r,original_eastern=eastern(clock(r['original'])).isoformat())));used.add(key)
    else:raise SystemExit('replay | stdin | locate | recent [ISO end] | shortlist [ISO end] | strict [ISO end]')
