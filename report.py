"""Run after collection. All times are UTC unless quoted from a page."""
from history import *
import xlsxwriter
from contextlib import closing
from collections import Counter

d=db()
def query(sql):return [dict(r) for r in d.execute(sql)]
allrows=query('select * from jobs order by i,title,pid')
us=query('select * from active_us order by original desc,title')
samples=[r for r in allrows if r['status']=='detail only']
end=clock(d.execute("select max(observed) from runs where scope='board'").fetchone()[0])
if not end:raise SystemExit("No board observations")
hot=[r for r in us if strict(r,end)]
groups=query('select * from vacancies order by i,group_id')
runs=query("select * from runs order by observed")
w=xlsxwriter.Workbook(os.getenv('SCOUT_REPORT','Pilot_results.xlsx'),dict(strings_to_urls=False,strings_to_formulas=False))
navy='#143049';teal='#00766C'
def style(**kw):return w.add_format(dict(font_name='Calibri',font_size=11,valign='vcenter',**kw))
title=style(bg_color=navy,font_color='white',bold=True,indent=1)
note=style(bg_color='#D9EFEC',font_color='#164943',text_wrap=True,indent=1)
hdr=style(bg_color=teal,font_color='white',bold=True,text_wrap=True)
body=[style(bg_color=b,font_color=navy,text_wrap=True) for b in ['#FFFFFF','#F1F5F9']]
url=style(font_color='#0060A5',underline=True)
def tab(name,caption,hint,labels,widths,rows,height=42):
    t=w.add_worksheet(name);t.hide_gridlines(2);t.set_tab_color(teal if name in ['Overview','Employer tests','Strict 24h'] else navy)
    t.set_zoom(85);t.freeze_panes(4,1);t.set_landscape();t.fit_to_pages(1,0)
    t.merge_range(0,0,0,len(labels)-1,caption,title);t.set_row(0,31)
    t.merge_range(1,0,1,len(labels)-1,hint,note);t.set_row(1,34)
    t.write_row(3,0,labels,hdr);t.set_row(3,34)
    for col,width in enumerate(widths):t.set_column(col,col,width)
    for j,row in enumerate(rows,4):
        t.set_row(j,height)
        for col,x in enumerate(row):
            if isinstance(x,str) and x.startswith('https://') and len(x)<2048:
                t.write_url(j,col,x,url,'Open link')
            else:t.write(j,col,x[:32767] if isinstance(x,str) else x,body[j%2])
    if rows:t.autofilter(3,0,len(rows)+3,len(labels)-1)
    else:t.write(4,0,'No matches',body[0])
    t.repeat_rows(0,3)
def et(s):
    t=clock(s)
    return eastern(t).strftime('%Y-%m-%d %H:%M %Z') if t else ''
def fmt(s):return s[:19].replace('T',' ') if s else ''
tab('Overview','01    |    Daily discovery pilot     /     23 selected employers',
    'US snapshot ending '+fmt(end.isoformat())+' UTC, '+et(end.isoformat())+'. A listed posting can close at any time.',
    ['Measure','Count','How to read this result'],[39,14,94],[
    ['Employer configuration',len(cfg),'11 needing validation, 10 browser cases and 2 missing original dates.'],
    ['Feed sources observed',len({x['i'] for x in us}),'Feeds and full boards with at least one US row. Check the Collections tab for successful reads and observation times.'],
    ['US postings',len(us),'Explicit US location or country. Warehouse names without country evidence stay outside this total.'],
    ['US requisition or ID groups',len(groups),'Shared requisitions can span multiple roles. Compare titles before treating groups as distinct vacancies.'],
    ['US original timestamps',sum(bool(clock(r['original'])) for r in us),'Greenhouse first_published is specific to a board posting. It does not establish the first opening of the underlying requisition.'],
    ['US strict matches',len(hot),'Exclusive lower bound and inclusive end. No credit for updates, new observations or relative labels.'],
    ['Detail samples',len(samples),'One known page per employer. Sample titles and locations use the reviewed workbook. No whole-board status inferred.'],
    ['Production sign-off',0,'This report does not certify unattended reliability. Review validation outputs and successive live runs.']],48)
res=[]
for i,c in cfg.items():
    a=[r for r in allrows if r['i']==i];v=[r for r in us if r['i']==i]
    scope='Feed' if c['feed'] else 'Full board' if any(r['i']==i and r['scope']=='board' for r in runs) else ('Detail only' if a else 'No read')
    why=c['review'] or ('Explicit first publication per posting' if i==80 else 'Created time excluded. Posting ID only' if i==63 else 'Whole board read. No verified publication time' if scope=='Full board' else 'Known page only. Discovery unproven')
    if not a:why='No stored observations for this employer'
    cand_n=d.execute('select count(*) from candidates where i=?',(i,)).fetchone()[0]
    if i==13 and d.execute('select count(*) from candidates where i=13 and first_seen is null').fetchone()[0]==40:why+=' • 2 pages of 20 links, no overlap'
    elif cand_n and not c['feed']:why+=f' • {cand_n} discovery links'
    res.append([c['name'],c['platform'],c['cohort'],scope,sum(r['i']==i for r in runs),len(a),len(v) if scope in ('Feed','Full board') else None,
      sum(bool(r['req']) for r in a),sum(bool(r['description']) for r in a),sum(bool(r['apply']) for r in a),
      sum(bool(r['original']) for r in a),sum(bool(r['updated']) for r in a),a[0]['date_label'] if a else '',
      'Post timestamp' if any(x['original'] for x in a) else 'No','Feed IDs' if c['feed'] and a else 'Board IDs' if scope=='Full board' else 'Link pilot' if cand_n and a else 'Unproven',why,c['feed'] or c['sample']])
tab('Employer tests','02    |    Retrieval evidence by employer','Field counts cover stored rows, including international listings. Body means content present. A captured application route may require login. No application was started.',
    ['Pilot employer','Platform','Prior class','Scope','Reads','Stored','US feed listed','Req IDs','Bodies','Apply routes','Original times','Updates','Raw date evidence','Strict 24h','Tracking','Qualification','Source'],[30,22,25,15,10,10,12,10,10,11,12,12,31,16,16,40,15],res,64)
def jobs(name,rows,hint):
    tab(name,name+'    /    '+str(len(rows))+' records',hint,
        ['Company','Title','Location','Job','Apply route','Req','Posting ID','First published UTC','First published New York','Updated UTC','First seen UTC','Last seen UTC','Status','Event','Date classification','Review','Source date label','Employment','Arrangement','Description / page text'],
        [25,39,36,14,14,16,23,23,23,23,23,23,15,16,28,28,30,16,16,85],
        [[x['company'],x['title'],x['location'],x['detail'],x['apply'],x['req'],x['pid'],fmt(x['original']),et(x['original']),fmt(x['updated']),fmt(x['first_seen']),fmt(x['last_seen']),x['status'],x['event'],x['reliability'],x['review'],x['date_label'],x['employment'],x['arrangement'],x['description']] for x in rows],65)
jobs('Strict 24h',hot,'Window ending '+fmt(end.isoformat())+' UTC. Only explicit US postings with an original publication clock and timezone qualify.')
jobs('US postings',us,'Full feed description text is in the last column. Expand the cell to read. Blank application links mean no separate verified route.')
jobs('Held for review',[r for r in allrows if r['us'] and r['review'] and r['status']=='listed'],'Listed US postings kept out of the US and strict sheets until the reason in Review is resolved.')
jobs('Page samples',samples,'Known detail pages only. Page text includes navigation and may contain placeholders. Source labels are preserved without assuming an original date.')
tab('Groups','Requisition groups    /    US feeds','The fallback key uses posting ID where requisite identifiers are missing. Review multi-title groups.',
    ['Employer','Key','Postings','Titles','Locations','First seen UTC','Last seen UTC'],[23,42,13,60,54,24,24],
    [[cfg[r['i']]['name'],r['group_id'],r['postings'],' | '.join(sorted({x['title'] for x in us if x['i']==r['i'] and x['group_id']==r['group_id']})),r['locations'],fmt(r['first_seen']),fmt(r['last_seen'])] for r in groups],60)
tab('Collections','Collection ledger','Recorded reads are successful observations or imported batches. Controlled test records use an isolated database.',
    ['Pilot employer','UTC time','Scope','Records','Events'],[39,35,16,12,55],[[cfg[r['i']]['name'],r['observed'],r['scope'],r['count'],str(dict(Counter(z[0] for z in d.execute('select event from events where i=? and observed=?',(r['i'],r['observed'])))))] for r in runs],32)
failures=[]
if os.getenv('SCOUT_QUEUE') and Path(os.environ['SCOUT_QUEUE']).exists():
    with closing(sqlite3.connect(os.environ['SCOUT_QUEUE'],timeout=30)) as q:
        if q.execute("select 1 from sqlite_master where name='failures'").fetchone():
            failures=q.execute('select * from failures order by at desc').fetchall()
tab('Failures','Failed or blocked collections','A failure is not evidence of zero jobs and never removes a stored job.',
    ['Run','Pilot employer','UTC time','Reason'],[24,39,24,110],
    [[run,cfg[i]['name'] if i in cfg else i,fmt(at),error] for run,i,at,error in failures],48)
m=[]
for file,mode in [('benchmark.json','Captured feed replay'),('http.json','Direct HTTP')]:
    b=read(file)
    for lang in ['python','rust']:
        x=b[lang]
        m.append([mode,lang,*([x['seconds'],x['peak_MiB'],x['postings'],x['us'],x['failed_boards'],' '.join(x['errors']) or 'See JSON for field coverage'] if isinstance(x,dict) else [None]*5+[x])])
tab('Benchmark','Packaged benchmark evidence','Saved metrics, separate from collection rows. Two boards per test. Wall time includes startup. Peak memory is for the top-level process. Browser retrieval is separate.',
    ['Path','Runtime','Seconds','Peak MiB','Rows','US','Failed boards','Limit'],[29,16,13,15,10,10,15,60],m,55)
tab('Change log','Job lifecycle events','Observed time is the collection clock. A new or modified record does not establish its original publication time.',
    ['Employer','Posting key','Observed UTC','Event','Current title','Link'],[32,40,30,22,60,16],
    [[cfg[r['i']]['name'],r['pid'],r['observed'],r['event'],r['title'],r['detail']] for r in query("select e.*,j.title,j.detail from events e join jobs j using(i,pid) where e.event not in ('existing','baseline') order by e.observed desc")])
w.close()
