"""Pilot CLI. Use from a writable extraction with Python 3.11+."""
import argparse,json,os,sqlite3,subprocess,sys,shutil,tempfile,zipfile,hashlib
from pathlib import Path
from datetime import datetime,timezone
from contextlib import closing,contextmanager

ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
EXE=ROOT/'target'/'release'/('scout.exe' if os.name=='nt' else 'scout')
PY=sys.executable
ENV=dict(os.environ,PYTHON=PY,PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
OUT=ROOT/'runs'
def run(*args,env=None,**kwargs):
    print('>',*args,flush=True)
    return subprocess.run(args,env=env or ENV,check=True,**kwargs)
def isolated(folder):
    return dict(ENV,SCOUT_DB=str(folder/'history.sqlite'),SCOUT_QUEUE=str(folder/'checkpoints.db'),
                SCOUT_REPORT=str(folder/'results.xlsx'),SCOUT_METRICS=str(folder/'benchmark.json'),
                SCOUT_COVERAGE=str(folder/'coverage.xlsx'))
def require(ok,msg):
    if not ok:raise RuntimeError(msg)
def integrity():
    for s in Path('SHA256SUMS.txt').read_text().splitlines():
        digest,name=s.split('  ',1)
        require(hashlib.sha256(Path(name).read_bytes()).hexdigest()==digest,'Changed file '+name)
    print('Packaged files match the original manifest.')
def check_db(path,initial=False,us=129,groups=90):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)) as d:
        require(d.execute('pragma integrity_check').fetchone()[0]=='ok','SQLite check failed')
        counts=[d.execute('select count(*) from '+t).fetchone()[0] for t in ['jobs','active_us','vacancies','runs','events']]
        require(counts==([241,us,groups,2,241] if initial else [262,us,groups,25,503]),str(counts))
        require(d.execute("select count(*) from active_us where original is not null").fetchone()[0]==us-14,'Clock count')
        print('Checked jobs, US postings, groups, runs, events',counts)
def demo():
    # The packaged baseline was written before warehouse names were mapped to verified addresses.
    check_db('history.sqlite',us=117,groups=79)
    dest=OUT/'demo'
    dest.mkdir(parents=True,exist_ok=True)
    env=isolated(dest)
    # A replay changes nothing in a database that already holds it, so start again.
    Path(env['SCOUT_DB']).unlink(missing_ok=True)
    run(PY,'-m','unittest','discover','-v',env=env)
    run(PY,'test_pilot.py',cwd=ROOT/'research'/'legacy',env=env)
    run(PY,'history.py','replay',env=env)
    run(PY,'fields.py',env=env)
    check_db(env['SCOUT_DB'])
    run(PY,'report.py',env=env)
    run(PY,'coverage.py',env=env)
    with zipfile.ZipFile(env['SCOUT_REPORT']) as z:
        require(z.testzip() is None and b'Change log' in z.read('xl/workbook.xml'),'Workbook failure')
    print('Offline demo passed. Open',env['SCOUT_REPORT'])
def build():
    require(shutil.which('cargo') and shutil.which('rustc'),'Rust stable and Cargo are required. See START_HERE.md.')
    locked=['--locked'] if Path('Cargo.lock').exists() else []
    run('cargo','test',*locked)
    run('cargo','build','--release','--locked')
    parity()
def parity():
    require(EXE.is_file(),'Run the Rust build first.')
    dest=OUT/'validation'
    dest.mkdir(parents=True,exist_ok=True)
    env=isolated(dest)
    run(PY,'compare.py',env=env)
    data=json.loads(Path(env['SCOUT_METRICS']).read_text())
    for lang in ('python','rust'):
        r=data[lang]
        require(r['exit']==0 and r['postings']==241 and r['us']==117 and r['failed_boards']==0,lang+' replay failed')
    require(data['shared']==241 and not data['id_mismatches'] and len(data['mismatches'])==10
        and not any(data['mismatches'].values()),'Field differences. Inspect runs/validation/benchmark.json')
    with tempfile.TemporaryDirectory() as tmp:
        tdir=Path(tmp)
        v=isolated(tdir)
        # 1. Stage one uncommitted payload exactly as a stopped bridge would leave it.
        from history import old_adapter,read,clock
        captures=read('first.json')
        cap_by_i={x['i']:x for x in captures}
        batch=old_adapter(captures[0])
        batch80=old_adapter(cap_by_i[80])
        t1_80=clock(cap_by_i[80]['time']).isoformat()
        t1_63=clock(cap_by_i[63]['time']).isoformat()
        with closing(sqlite3.connect(v['SCOUT_QUEUE'])) as d:
            d.execute('create table queue(k text primary key,payload text,done integer)')
            d.execute("insert into queue values(?,?,0)",('test/'+str(batch['i']),json.dumps(batch)))
            d.commit()
        for _ in range(2):
            run(EXE,'ingest','test',env=v)
            check_db(v['SCOUT_DB'],initial=True)
        with closing(sqlite3.connect(v['SCOUT_QUEUE'])) as d:
            require(d.execute("select count(*) from queue where done=1 and payload=''").fetchone()[0]==2,'Uncommitted queue')

        # 2. Forced stop after history commit (advancing last_seen to repeat time t2) but before checkpoint completion.
        rep=next(r for r in read('evidence.json')['proof']['repeat'] if r['i']==80)
        t2_80=clock(rep['time']).isoformat()
        require(t2_80>t1_80,'Expected repeat timestamp after initial capture')
        batch2=old_adapter(dict(cap_by_i[80],time=rep['time']))
        with closing(sqlite3.connect(v['SCOUT_QUEUE'])) as d:
            d.execute("insert into queue values(?,?,0)",('stoptest/80',json.dumps(batch2)))
            d.commit()
        kill_py=tdir/'kill_after_commit.py'
        pid_file=tdir/'scout.pid'
        kill_py.write_text(
            "import os,sys,time,subprocess\n"
            "from pathlib import Path\n"
            "r=subprocess.run([os.environ['REAL_PY'],*sys.argv[1:]])\n"
            "if r.returncode!=0:sys.exit(r.returncode)\n"
            "pf=Path(os.environ['KILL_PID_FILE'])\n"
            "while not pf.exists():time.sleep(0.01)\n"
            "os.kill(int(pf.read_text().strip()),9)\n",
            encoding='utf-8',
        )
        if os.name=='nt':
            wrapper=tdir/'kill_py.cmd'
            wrapper.write_text('@echo off\r\n"%REAL_PY%" "%KILL_SCRIPT%" %*\r\n',encoding='utf-8')
        else:
            wrapper=tdir/'kill_py.sh'
            wrapper.write_text('#!/bin/sh\nexec "$REAL_PY" "$KILL_SCRIPT" "$@"\n',encoding='utf-8')
            wrapper.chmod(0o755)
        kill_env=dict(v,PYTHON=str(wrapper),REAL_PY=PY,KILL_SCRIPT=str(kill_py),KILL_PID_FILE=str(pid_file))
        proc=subprocess.Popen([str(EXE),'ingest','stoptest'],env=kill_env,stderr=subprocess.PIPE)
        pid_file.write_text(str(proc.pid),encoding='utf-8')
        proc.communicate(timeout=30)
        require(proc.returncode!=0,'Expected forced stop before checkpoint update')
        with closing(sqlite3.connect(v['SCOUT_QUEUE'])) as q,closing(sqlite3.connect(v['SCOUT_DB'])) as h:
            require(q.execute("select done from queue where k='stoptest/80'").fetchone()[0]==0,'Checkpoint marked done despite stop')
            require(h.execute("select count(*) from runs").fetchone()[0]==3,'History commit did not precede stop')
            require(h.execute("select count(*) from events").fetchone()[0]==468,'Unexpected pre-resume event count')
        run(EXE,'ingest','stoptest',env=v)
        with closing(sqlite3.connect(v['SCOUT_QUEUE'])) as q,closing(sqlite3.connect(v['SCOUT_DB'])) as h:
            require(h.execute('pragma integrity_check').fetchone()[0]=='ok','Integrity failed after forced-stop recovery')
            require(q.execute("select count(*) from queue where done=1 and payload=''").fetchone()[0]==4,'Unfinished checkpoints after resume')
            require(q.execute("select count(*) from queue where done=0").fetchone()[0]==0,'Pending rows left after resume')
            require(h.execute("select count(*) from events").fetchone()[0]==468,'Duplicate events after forced-stop recovery')
            require(h.execute("select count(*) from jobs where status='listed' and misses=0").fetchone()[0]==241,'Inconsistent job status')
            require(h.execute("select count(*) from jobs where i=80 and first_seen=? and last_seen=?",(t1_80,t2_80)).fetchone()[0]==227,'Lost last_seen on employer 80')
            require(h.execute("select count(*) from jobs where i=63 and first_seen=? and last_seen=?",(t1_63,t1_63)).fetchone()[0]==14,'Lost timestamps on employer 63')

        # 3. Pending invalid payload quarantine without allowing false removals.
        depleted=dict(i=80,time='2026-12-14T00:00:00Z',jobs=batch80['jobs'][:1])
        malformed=dict(i=63,time='invalid-clock',jobs=[])
        with closing(sqlite3.connect(v['SCOUT_QUEUE'])) as q:
            q.execute("insert into queue values('badloss/80',?,0)",(json.dumps(depleted),))
            q.execute("insert into queue values('badclock/63',?,0)",(json.dumps(malformed),))
            q.commit()
        bad=subprocess.run([str(EXE),'ingest','afterbad'],env=v,capture_output=True,text=True)
        require(bad.returncode!=0 and '80' in bad.stderr and '63' in bad.stderr,'Quarantine run must exit nonzero naming employers')
        with closing(sqlite3.connect(v['SCOUT_QUEUE'])) as q,closing(sqlite3.connect(v['SCOUT_DB'])) as h:
            require(q.execute("select count(*) from quarantine").fetchone()[0]==2,'Quarantine did not preserve both bad batches')
            require(q.execute("select count(*) from queue where done=2 and payload=''").fetchone()[0]==2,'Queue did not mark quarantined rows')
            require(q.execute("select count(*) from queue where done=0").fetchone()[0]==0,'Pending rows remained after quarantine')
            require(h.execute("select count(*) from jobs where status='listed' and misses=0").fetchone()[0]==241,'False removal or miss recorded')
            require(h.execute("select count(*) from active_us").fetchone()[0]==129,'Active US changed after invalid batch')
            require(h.execute("select count(*) from events").fetchone()[0]==468,'Events mutated by rejected batch')
        rerun_bad=subprocess.run([str(EXE),'collect','badloss'],env=v,capture_output=True,text=True)
        require(rerun_bad.returncode!=0 and 'quarantined' in rerun_bad.stderr,'Quarantined run ID must stay blocked')
        run(EXE,'ingest','afterbad',env=v)

        # 4. Wrong history path and overlapping execution refusal.
        wrong=subprocess.run([str(EXE),'ingest','wrongdb'],env=dict(v,SCOUT_DB=str(tdir/'wrong.sqlite')),capture_output=True,text=True)
        require(wrong.returncode!=0 and 'wrong history database' in wrong.stderr,'Wrong history path not rejected')
        require(not (tdir/'wrong.sqlite').exists(),'Wrong history database should not be created')
        with open(v['SCOUT_QUEUE']+'.lock','a+b') as lk:
            if os.name=='nt':
                import msvcrt
                lk.seek(0)
                msvcrt.locking(lk.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(lk,fcntl.LOCK_EX|fcntl.LOCK_NB)
            overlap=subprocess.run([str(EXE),'ingest','overlap'],env=v,capture_output=True,text=True)
            require(overlap.returncode!=0 and 'overlapping execution' in overlap.stderr,'Overlapping execution not rejected')
    print('Rust parity and recovery passed.')
@contextmanager
def alone(path,why):
    """Hold an OS lock while this process works. Windows and Linux both drop it when the process ends."""
    with open(path,'a+b') as lock:
        try:
            if os.name=='nt':
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:raise SystemExit(why) from None
        yield
def personal(a,base,env):
    """Match against the resume when there is one, then write the reports."""
    resume=a.resume or os.getenv('SCOUT_RESUME') or (ROOT/'private'/'resume.md' if (ROOT/'private'/'resume.md').exists() else None)
    run(PY,'fields.py',env=env)
    if resume:run(PY,'match.py',str(resume),str(base),env=env)
    else:print('No personal shortlist: give the resume with --resume FILE.md or save it as private/resume.md')
    run(PY,'report.py',env=env)
def live(a):
    require(a.folder.isascii() and a.folder.replace('-','').replace('_','').isalnum(),'Invalid folder name')
    base=OUT/a.folder
    base.mkdir(parents=True,exist_ok=True)
    env=isolated(base)
    if a.strict:env['SCOUT_STRICT']='1'
    if a.action=='report':
        require(Path(env['SCOUT_DB']).exists(),'No live history')
        run(PY,'report.py',env=env)
        return
    if a.action=='match':
        require(Path(env['SCOUT_DB']).exists(),'No live history')
        run(PY,'history.py','locate',env=env)
        personal(a,base,env)
        return
    if a.action=='compare-live':
        env['SCOUT_METRICS']=str(base/'http.json')
        require(EXE.is_file(),'Build and validate Rust first.')
        run(PY,'compare.py','--live',env=env)
        data=json.loads((base/'http.json').read_text())
        require(all(data[k]['exit']==0 and not data[k]['failed_boards'] for k in ['python','rust']),'Review live errors in runs/live/http.json')
        return
    key=a.run_id or datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    require(key.isascii() and key.replace('-','').replace('_','').isalnum(),'Invalid run ID')
    if a.action=='collect':
        require(EXE.is_file(),'Build and validate Rust first.')
        args=[EXE,'collect',key]+['--'+x for x in ('boards','browser') if getattr(a,x)]+(['--only',a.only] if a.only else [])
    else:
        require(not (a.browser or a.boards or a.only),'The Python reference uses feeds only.')
        args=[PY,'reference.py']
    log=base/(key+'.log')
    print('Collection ID',key,' | diagnostic log',log)
    # Two copies of JobScout on one computer would together exceed the request limits of a portal.
    with alone(base/'writer.lock','Another run is using '+str(base)),alone(Path(tempfile.gettempdir())/'jobscout-portals.lock','Another JobScout copy is reading the portals. Start again when it has finished.'):
        with log.open('ab') as out:
            print('>',*args,flush=True)
            failed=subprocess.run(args,env=env,stderr=out).returncode
        # One blocked employer must not hide the others. Report what was stored, then fail.
        require(Path(env['SCOUT_DB']).exists(),'Nothing collected. See '+str(log))
        run(PY,'history.py','shortlist',env=env)
        personal(a,base,env)
        run(PY,'coverage.py',env=env)
        with (base/'recent.jsonl').open('wb') as out:
            run(PY,'history.py','recent',env=env,stdout=out)
        if a.strict:
            with (base/'strict.jsonl').open('wb') as out:
                run(PY,'history.py','strict',env=env,stdout=out)
    print('Live outputs in',base)
    if failed:raise SystemExit('Some employers failed. See the Failures sheet and '+str(log))
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['integrity','demo','build','parity','collect','reference','match','report','compare-live'])
    parser.add_argument('--run-id')
    parser.add_argument('--boards',action='store_true',help='also read every full board in employers.json')
    parser.add_argument('--browser',action='store_true',help='also probe one known page on the other portals')
    parser.add_argument('--only',metavar='IDS',help='limit the collection to these employer IDs, such as 5,10')
    parser.add_argument('--folder',default='live',help='folder under runs/ for the databases and reports, default live')
    parser.add_argument('--resume',metavar='FILE',help='resume in Markdown for the personal shortlist. It stays on this computer.')
    parser.add_argument('--strict',action='store_true',help='also report exact timestamps of the last 24 hours')
    a=parser.parse_args()
    if a.action in ['integrity','demo','build','parity']:globals()[a.action]()
    else:live(a)
