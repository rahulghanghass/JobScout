"""Compare isolated parsers on identical input. --live runs feed-only HTTP tests separately."""
import os,sys,time,json,subprocess,sysconfig,tempfile,shutil
from pathlib import Path

def worker(live):
    from history import cfg,read,old_adapter,now
    if live:
        from reference import fetch
        for c in cfg.values():
            if not c['feed']:continue
            try:print(json.dumps(fetch(c)))
            except Exception as e:print(json.dumps(dict(i=c['i'],error=str(e))))
    else:
        for s in read('first.json'):print(json.dumps(old_adapter(s)))
def measure(args,env):
    start=time.perf_counter()
    with tempfile.TemporaryFile() as f,tempfile.TemporaryFile() as log:
        p=subprocess.Popen(args,stdout=f,stderr=log,env=env)
        if os.name=='nt':
            import ctypes as ct
            p.wait()
            class Counters(ct.Structure):
                _fields_=[('cb',ct.c_uint32),('faults',ct.c_uint32)]+[(k,ct.c_size_t) for k in 'abcdefgh']
            m=Counters()
            ok=ct.windll.psapi.GetProcessMemoryInfo(ct.c_void_p(int(p._handle)),ct.byref(m),ct.sizeof(m))
            peak=m.a if ok else None
        else:
            _,status,usage=os.wait4(p.pid,0)
            p.returncode=os.waitstatus_to_exitcode(status)
            peak=usage.ru_maxrss*(1 if sys.platform=='darwin' else 1024)
        elapsed=time.perf_counter()-start
        f.seek(0);log.seek(0)
        return dict(seconds=round(elapsed,4),peak_MiB=round(peak/1048576,2) if peak else None,exit=p.returncode,
            log=log.read().decode(errors='replace')[-1000:]),[json.loads(l) for l in f]
def index(rows,already_plain=False):
    from history import plain
    fields='title company location explicit_us requisition description detail apply first_published updated'.split()
    return {(s['i'],j['posting_id']):{k:plain(j[k]) if k=='description' and not already_plain else j.get(k) for k in fields}
        for s in rows for j in s.get('jobs',[])}
def summarize(m,rows,already_plain=False):
    z=index(rows,already_plain)
    m.update(postings=len(z),us=sum(x['explicit_us'] for x in z.values()),
        failed_boards=2-len({k[0] for k in z}),errors=[x['error'] for x in rows if 'error' in x],
        coverage={k:sum(v[k] is not None and v[k]!='' for v in z.values()) for k in next(iter(z.values()),{})})
    return z
def main(live):
    exe=Path('target/release/scout'+('.exe' if os.name=='nt' else '')).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        # The base interpreter avoids the launcher process of a virtual environment, so it needs the package path.
        env=dict(os.environ,PYTHONUTF8='1',PYTHONPATH=sysconfig.get_path('purelib'),PYTHON=sys.executable,SCOUT_QUEUE=str(Path(tmp)/'test.queue'),SCOUT_DB=str(Path(tmp)/'test.sqlite'))
        py=getattr(sys,'_base_executable',sys.executable)
        m,rows=measure([py,'compare.py','worker']+(['--live'] if live else []),env)
        a=summarize(m,rows)
        report={'python':m,'rust':'No release executable'}
        if exe.exists():
            if live:
                import sqlite3
                time.sleep(4)
                for name in ('history.py','legacy.py','rules.py','identity.py','employers.json','locations.json'):shutil.copy(name,tmp)
                cwd=os.getcwd()
                try:
                    os.chdir(tmp)
                    n,res=measure([exe,'collect','comparison'],env)
                    if Path('test.sqlite').exists():
                        d=sqlite3.connect('test.sqlite')
                        for i,stamp in d.execute('select i,observed from runs'):
                            names='posting_id group requisition company title location explicit_us description detail apply first_published updated'.split()
                            jobs=[dict(zip(names,v[1:])) for v in d.execute('select * from jobs where i=?',(i,))]
                            res.append(dict(i=i,jobs=jobs))
                        d.close()
                finally:os.chdir(cwd)
                # Compare both live paths after common history formatting.
                from history import db,apply_batch
                d=db(':memory:')
                for s in rows:
                    if s.get('jobs'):apply_batch(d,s)
                for k in a:
                    x=d.execute('select * from jobs where i=? and pid=?',k).fetchone()
                    a[k].update(company=x['company'],explicit_us=bool(x['us']),first_published=x['original'],updated=x['updated'],apply=x['apply'])
            else:n,res=measure([exe,'replay'],env)
            b=summarize(n,res,live)
            report.update(rust=n,id_mismatches=len(a.keys()^b.keys()),shared=len(a.keys()&b.keys()),
                mismatches={field:sum(a[k][field]!=b[k][field] for k in a.keys()&b.keys()) for field in next(iter(a.values()),{})})
        s=json.dumps(report,indent=2)
        Path(os.getenv('SCOUT_METRICS') or ('http.json' if live else 'benchmark.json')).write_text(s)
        print(s)
if __name__=='__main__':
    (worker if 'worker' in sys.argv else main)('--live' in sys.argv)
