"""Read-only pilot adapters. See README.md. Python 3.11+."""
import argparse, json, html, re
from datetime import datetime, timezone, timedelta
from collections import Counter
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlsplit
from html.parser import HTMLParser

ROOT=Path(__file__).resolve().parent
CONFIG=json.loads((ROOT/'boards.json').read_text(encoding='utf8'))

def clock(s):
    if not s or not isinstance(s,str): return None
    try: v=datetime.fromisoformat(s)
    except ValueError: return None
    return v.astimezone(timezone.utc) if v.tzinfo and 'T' in s else None

def recent(first,end):
    t=clock(first)
    if t is None or t>end: return None
    return end-timedelta(hours=24)<t<=end

def feed(platform,obj,end):
    if platform=='Lever': items=obj
    elif platform=='Greenhouse': items=obj['jobs']
    elif platform=='SmartRecruiters': items=obj['content'] if 'content' in obj else [obj]
    else: raise ValueError('Not a supported JSON source')
    if not isinstance(items,list): raise ValueError('Unexpected feed')
    result=[]
    for j in items:
        loc=j.get('location') or {}
        if platform=='Greenhouse':
            place=loc.get('name','')
            us=bool(re.search(r'United States|U\.S\. Remote',place,re.I))
            title,company,req,desc,url,apply=j.get('title'),j.get('company_name'),j.get('requisition_id'),html.unescape(j.get('content') or ''),j.get('absolute_url'),None
            first=j.get('first_published')
        elif platform=='Lever':
            place=j['categories'].get('location')
            us=(j.get('country') or '').upper()=='US'
            desc='\n'.join(filter(None,[j.get('descriptionPlain'),*[x.get('text','')+'\n'+x.get('content','') for x in j.get('lists',[])],j.get('additionalPlain')]))
            title,company,req,url,apply,first=j.get('text'),None,None,j.get('hostedUrl'),j.get('applyUrl'),None
        else:
            us=(loc.get('country') or '').upper()=='US'
            place=loc.get('fullLocation') or loc.get('city')
            title,company,req,url,apply,first=j.get('name'),j.get('company',{}).get('name'),None,j.get('postingUrl') or j.get('ref'),j.get('applyUrl'),None
            desc='\n'.join(v.get('text') or '' for v in j.get('jobAd',{}).get('sections',{}).values() if isinstance(v,dict))
        result.append(dict(posting_id=str(j['id']),title=title,company=company,location=place,explicit_us=us,
            requisition=req,description=desc,detail=url,apply=apply,first_published=first,updated=j.get('updated_at'),
            created=j.get('createdAt'),released=j.get('releasedDate'),reference=j.get('refNumber'),
            active_flag=j.get('active'),within_24h=recent(first,end)))
    counts=Counter(x['requisition'] for x in result if x['explicit_us'] and x['requisition'])
    for x in result:
        x['unique_us_req']=bool(x['explicit_us'] and x['requisition'] and counts[x['requisition']]==1)
    return result

# Candidate links only. Do not infer URLs from job IDs.
PATHS={'Workday':r'/job/', 'Oracle Recruiting Cloud':r'/job/|/jobs/preview/|/job-\d/|/jobs/[^/?]{6,}',
 'iCIMS':r'/jobs/\d+', 'Taleo':r'jobdetail\.ftl|/en/job/', 'Taleo Business Edition':r'viewRequisition',
 'PageUp':r'/jobs?/(?!search)[^/?]+', 'Avature':r'/JobDetail/', 'Cornerstone':r'/requisition/',
 'ADP Workforce Now':r'[?&]jobId=', 'Dayforce':r'/jobs/\d+', 'Jobvite':r'/jobs/\d+', 'PeopleAdmin':r'/postings/\d+',
 'Trakstar Hire':r'/jobs/[^/]+', 'GovernmentJobs / NEOGOV':r'/jobs/\d+', 'Zoho Recruit':r'/jobs/careers/\d+'}
class JobHTML(HTMLParser):
    def __init__(self):
        super().__init__();self.inside=False;self.blocks=[];self.links=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='script' and a.get('type')=='application/ld+json':self.inside=True
        if tag=='a' and a.get('href'):self.links.append(a['href'])
    def handle_endtag(self,tag):
        if tag=='script':self.inside=False
    def handle_data(self,d):
        if self.inside:
            try:self.blocks.append(json.loads(d))
            except ValueError:pass

def postings(v):
    if isinstance(v,list):
        for x in v:yield from postings(x)
    elif isinstance(v,dict):
        if v.get('@type')=='JobPosting': yield v
        if '@graph' in v:yield from postings(v['@graph'])

def rendered(platform,s):
    # Visible text from one job only. Also accepts a rendered snapshot with labeled links.
    text=s['text'].replace('\xa0',' ')
    def field(p):
        m=re.search(p,text,re.I|re.M)
        return m[1].strip() if m else None
    req=field(r'(?:job requisition id|requisition (?:id|number)|req (?:id|#)|req #|job number|job identification|job no|job code|job id|requisition|posting number|reference|req #|position number)\s*[:#|.]*\s*([\w-]*\d[\w-]*)\b')
    if platform=='PageUp' and not req:req=field(r'^\s*[*]?\s*(\d{6})\s*$')
    if platform=='Taleo' and not req:req=field(r'\(([\w-]*\d{4}[\w-]*)\)')
    if platform=='Workday':date=field(r'\b(Posted (?:Today|Yesterday|\d+\+? Days? Ago))')
    elif platform=='ADP Workforce Now':date=field(r'(\d+ days? ago)')
    else:date=field(r'(?:posting date|date posted|posted date|job posting|opening date|opening on|advertised|posted on|open date|^Posted )\s*[:|]?\s*([^\n]{3,72})')
    links=s.get('links',[])
    apply=next((u for label,u in links if re.search(r'\bapply\b',label,re.I) and u.startswith('https://') and not re.search('internal|how to apply',label,re.I)),None)
    candidates=[u for _,u in links if platform in PATHS and re.search(PATHS[platform],u,re.I) and not re.search(r'/apply|/login|/referral',u,re.I)]
    return dict(id_candidate=req,date_label=date,apply_candidate=apply,details=list(dict.fromkeys(candidates)),
        title_candidate=field(r'^(.+?) page is loaded$') if platform=='Workday' else s.get('heading'),
        location_candidate=field(r'^locations?\s*\n([^\n]+)'),
        raw_detail=text,source_url=s.get("url"),links=links,within_24h=None)

class StopRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):return None

def fetch(url):
    # One GET. Respect denials and rate limits. No credentials, retries or form navigation.
    if not url.startswith('https://'):raise ValueError('HTTPS only')
    with build_opener(StopRedirect).open(Request(url,headers={'User-Agent':'PilotReadOnly/1.0'}),timeout=30) as r:
        data=r.read(25000001)
        if len(data)>25000000:raise ValueError('Response exceeds cap')
        return data.decode('utf-8-sig')

def browser_sample(c,choice):
    """Optional single-page probe. A choice is an exact, visible job title."""
    from playwright.sync_api import sync_playwright
    p=c['platform']
    with sync_playwright() as pw:
        b=pw.chromium.launch()
        try:
            page=b.new_page()
            page.set_default_timeout(12000)
            r=page.goto(c['board'],wait_until='load',timeout=30000)
            if not r or r.status>=400:raise RuntimeError('Access failed')
            def capture(frame):
                text=frame.locator('body').inner_text()
                if re.search(r'confirm you.re human|captcha|access denied|security check',text,re.I):
                    raise RuntimeError('Manual review required')
                return dict(text=text,links=frame.locator('a[href]').evaluate_all('els=>els.map(a=>[a.innerText,a.href])'),
                    heading=frame.locator('h1').first.inner_text() if frame.locator('h1').count() else None,url=frame.url)
            capture(page)
            if p=='iCIMS' and page.locator('iframe[name="icims_content_iframe"]').count():
                frame=page.frame(name='icims_content_iframe')
            else:frame=page
            if choice:
                if re.search(r'apply|log ?in|sign ?in|register|submit|upload|save job',choice,re.I):
                    raise ValueError('Select a job title only')
                link=frame.get_by_role('link',name=choice,exact=True)
                link.first.wait_for()
                if link.count()!=1:raise ValueError('Ambiguous job title')
                href=link.get_attribute('href') or ''
                if re.search(r'apply|login|register|submit|referral|javascript:',href,re.I):raise ValueError('Not a detail link')
                if href:
                    from urllib.parse import urljoin
                    u=urljoin(frame.url,href)
                    if urlsplit(u).hostname!=urlsplit(frame.url).hostname or not u.startswith('https://') or not re.search(PATHS[p],u,re.I):
                        raise ValueError('Unrecognized detail route')
                    response=page.goto(u,wait_until='load')
                    if not response or response.status>=400:raise RuntimeError('Detail unavailable')
                    frame=page
                elif p in ('Oracle Recruiting Cloud','ADP Workforce Now'):
                    link.click()
                else:raise ValueError('No recognizable detail target')
                marker={'Workday':'job requisition id','ADP Workforce Now':'Requisition ID',
                    'Oracle Recruiting Cloud':'Job Identification|Requisition|Job Description',
                    'Taleo':'Job Description','PageUp':'Apply Now|Apply for this job|Job no'}.get(p,'Qualifications|Responsibilities|Job Description|Apply Now|Requirements')
                frame.get_by_text(re.compile(marker,re.I)).first.wait_for()
            else:
                try:
                    frame.wait_for_function("""pattern => Array.from(document.querySelectorAll("a[href]")).some(a=>new RegExp(pattern,"i").test(a.href))""",arg=PATHS[p],timeout=9000)
                except Exception:pass
            return capture(frame)
        finally:b.close()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('row',choices=CONFIG,help='Pilot 100 Excel row')
    ap.add_argument('--end',help='ISO 8601 with offset')
    src=ap.add_mutually_exclusive_group(required=True)
    src.add_argument('--file',type=Path,help='Feed JSON, HTML or rendered snapshot JSON')
    src.add_argument('--live',action='store_true',help='Single permitted public feed request')
    src.add_argument('--browser',action='store_true',help='One public board, when permitted. Requires Playwright.')
    ap.add_argument('--title',help='Optional exact visible detail link title on first page')
    a=ap.parse_args();c=CONFIG[a.row];p=c['platform']
    end=clock(a.end) if a.end else datetime.now(timezone.utc)
    if not end:ap.error('Supply a zoned end timestamp')
    if a.browser:
        if p not in PATHS:ap.error('No browser adapter')
        obj=browser_sample(c,a.title)
    else:
        if a.live and not c.get('feed'):ap.error('No allowlisted feed')
        raw=fetch(c['feed']) if a.live else a.file.read_text(encoding='utf-8-sig')
        if raw.lstrip().startswith('<'):
            if a.live:raise ValueError('HTML returned by feed')
            h=JobHTML();h.feed(raw)
            print(json.dumps({'unverified_schema':list(postings(h.blocks)),'links':h.links},ensure_ascii=False));return
        obj=json.loads(raw)
    if isinstance(obj,dict) and 'text' in obj: result=rendered(p,obj)
    else:
        rows=feed(p,obj,end)
        result={'count':len(rows),'total_reported':obj.get('totalFound',obj.get('meta',{}).get('total')) if isinstance(obj,dict) else None,
           'explicit_us':[x for x in rows if x['explicit_us']],'other_or_uncertain':[x for x in rows if not x['explicit_us']]}
    print(json.dumps(dict(board=c,window_end=end.isoformat(),result=result),indent=2))
if __name__=='__main__':main()
