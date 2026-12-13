"""Independent read-only Python HTTP reference for the pilot feeds."""
import json,sys,time
from history import cfg,db,apply_batch,old_adapter,now
from urllib.request import build_opener,HTTPRedirectHandler,Request
from urllib.error import HTTPError,URLError
from urllib.parse import urlsplit
class Stop(HTTPRedirectHandler):
    def redirect_request(self,*a):return None
last={}
def fetch(c):
    host=urlsplit(c['feed']).hostname
    for n in range(3):
        time.sleep(max(0,last.get(host,0)+max(3,c['seconds'])-time.monotonic()))
        last[host]=time.monotonic()
        try:
            with build_opener(Stop).open(Request(c['feed'],headers={'User-Agent':'PilotJobScout/0.1'}),timeout=40) as r:
                if r.status!=200 or r.headers.get('Link'):raise ValueError("partial response")
                return old_adapter(dict(i=c['i'],time=now(),obj=json.load(r)))
        except HTTPError as e:
            if e.code not in (502,503,504) or e.headers.get('Retry-After') or n==2:raise
        except (URLError,TimeoutError) as e:
            if not isinstance(getattr(e,'reason',e),TimeoutError) or n==2:raise
        time.sleep(4*2**n)
def collect():
    d=db()
    errors=0
    for c in cfg.values():
        if not c['feed']:continue
        try:
            s=fetch(c)
            apply_batch(d,s)
            print(json.dumps(dict(i=c['i'],rows=len(s['jobs']),time=s['time'])))
        except Exception as ex:
            errors+=1
            print(json.dumps(dict(i=c['i'],error=str(ex),time=now())),file=sys.stderr)
    return bool(errors)
if __name__=='__main__':sys.exit(collect())
