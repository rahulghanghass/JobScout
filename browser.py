"""One permitted detail probe, plus bounded Workday link discovery. No sign-ins."""
import sys,time,json,re
from history import cfg,now,browser_job
from playwright.sync_api import sync_playwright
from urllib.parse import urlsplit

def permitted(page,url):
    response=page.goto(url,wait_until='domcontentloaded',timeout=40000)
    if not response or response.status!=200 or urlsplit(page.url).hostname!=urlsplit(url).hostname:
        raise ValueError('navigation refused, redirected or unavailable')
    if re.search('captcha|verify you are human|access denied',page.locator('body').inner_text(),re.I):
        raise ValueError('access check')
def workday(page,c):
    permitted(page,c['board'])
    links=page.locator('a[href*="/job/"]')
    pages=[]
    for n in [1,2]:
        links.first.wait_for(state='visible')
        if n==2 and links.first.evaluate('(a)=>a.href')==pages[0][0]:
            raise ValueError('repeated page')
        urls=links.evaluate_all('(a)=>a.map(x=>x.href)')
        if not urls or (pages and set(pages[0]) & set(urls)):raise ValueError('pagination overlap')
        pages.append(urls)
        if n==1:
            b=page.get_by_role('button',name='page 2',exact=True)
            if not b.count():break
            time.sleep(max(c['seconds'],3))
            b.click()
            page.wait_for_function("""u=>document.querySelector('a[href*="/job/"]') &&
                document.querySelector('a[href*="/job/"]').href!==u""",arg=urls[0])
    return pages
def probe(page,c):
    permitted(page,c['sample'])
    frame=page
    if c['i'] in (31,61):
        page.locator('iframe[src*="icims"]').first.wait_for(state='attached')
        frame=page.frame_locator('iframe[src*="icims"]').first
    frame.get_by_text(c['identifier'],exact=False).first.wait_for(timeout=9000,state='visible') if c['i'] in [13,18,30,89] else frame.get_by_text(re.compile('responsibilities|qualifications|description|experience|requirements',re.I)).first.wait_for(timeout=15000)
    s=dict(i=c['i'],url=page.url,time=now(),text=frame.locator('body').inner_text(),
        links=frame.locator('a[href]').evaluate_all("""a=>a.filter(x=>/^apply/i.test(x.innerText.trim())).map(x=>[x.innerText,x.href])"""))
    browser_job(s)
    return s
if __name__=='__main__':
    c=cfg[int(sys.argv[1])]
    if c['feed']:raise ValueError('use public feed')
    with sync_playwright() as p:
        b=p.chromium.launch()
        try:
            page=b.new_page()
            pages=[]
            if c['platform']=='Workday':
                pages=workday(page,c)
                time.sleep(max(3,c['seconds']))
            s=probe(page,c)
            s['pages']=pages
            print(json.dumps(s))
        finally:b.close()
