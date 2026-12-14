"""Run after collection. All times are UTC unless quoted from a page."""
from history import *
import xlsxwriter
from contextlib import closing
from collections import Counter
from rules import window
from fields import FIELDS
from match import relevant,sponsorship,wanted

d=db()
def et(s):
    t=clock(s)
    return eastern(t).strftime('%Y-%m-%d %H:%M %Z') if t else ''
def fmt(s):return s[:19].replace('T',' ') if s else ''
def query(sql):return [dict(r) for r in d.execute(sql)]
allrows=query('select * from jobs order by i,title,pid')
us=query('select * from active_us order by original desc,title')
samples=[r for r in allrows if r['status']=='detail only']
end=clock(d.execute("select max(observed) from runs where scope<>'detail'").fetchone()[0])
if not end:raise SystemExit("No board observations")
hot=list(recent_rows(d,end))
first,_=window(end)
span=eastern(first).strftime('%Y-%m-%d %H:%M %Z')+' to '+et(end.isoformat())
today=query("select j.*,s.at from shortlist s join active_us j using(i,pid) where s.at='"+end.isoformat()+"' order by j.posted_day desc,j.title")
earlier=d.execute('select count(*) from shortlist where at<>?',(end.isoformat(),)).fetchone()[0]
def stored(table,order):return query(f'select * from {table} order by {order}') if d.execute('select 1 from sqlite_master where name=?',(table,)).fetchone() else []
matches=stored('matches','score desc')
delivered={(r['i'],r['pid']):r['at'] for r in stored('recommended_undated','at')+stored('recommended','at')}
undated=[r for r in us if r['date_class']==5 and r['first_seen']>=first.isoformat()]
reposts=[r for r in us if r['date_class']==4 and r['last_seen']>=first.isoformat()]
unknown=[r for r in allrows if r['geo']=='Unknown' and r['status']=='listed']
has_fields=d.execute("select 1 from sqlite_master where name='job_fields'").fetchone()
derived={(r['i'],r['pid']):json.loads(r['fields']) for r in query('select * from job_fields')} if has_fields else {}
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
    t=w.add_worksheet(name);t.hide_gridlines(2);t.set_tab_color(teal if name in ['Overview','Newly discovered','Matching','Recent Postings','Employer tests'] else navy)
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
tab('Overview','01    |    Daily discovery pilot     /     '+str(len(cfg))+' selected employers',
    'US snapshot ending '+et(end.isoformat())+'. Recent means '+span+'. A listed posting can close at any time.',
    ['Measure','Count','How to read this result'],[39,14,94],[
    ['Employers in the pilot',len(cfg),'The fixed list in employers.json. Employer_coverage.xlsx shows the retrieval status of each one.'],
    ['Employers with a whole-board read',len({r['i'] for r in runs if r['scope']=='board'}),'Read successfully at least once. The Collections sheet has the times and the Failures sheet the refusals.'],
    ['Employers with a partial list',len({r['i'] for r in runs if r['scope']=='partial'}),'The portal states another number of jobs than it showed. Jobs are added, and none is marked as removed by such a read.'],
    ['US postings',len(us),'US country field, US location text or a verified entry in locations.json. Postings held for review are not included.'],
    ['US requisition or ID groups',len(groups),'Shared requisitions can span multiple roles. Compare titles before treating groups as distinct vacancies.'],
    ['Recent Postings',len(hot),'Published from midnight of the previous day, New York time, to the last scan. Evidence classes 1 to 3 only.'],
    ['Newly discovered',len(today),'Recent postings that no earlier run listed. Found, not recommended. Listed by earlier runs: '+str(earlier)+'.'],
    ['Set aside by title',sum(not relevant(r['title']) for r in us),'US postings with a clearly unrelated title, such as nursing. Stored, but neither described nor matched. The lists are in matching.json.'],
    ['Evaluated against the resume',len(matches),'US postings with a relevant title and a description. '+(', '.join(f'{k}: {n}' for k,n in Counter(r['outcome'] for r in matches).most_common()) or 'No resume was given')+'. See the Matching sheet.'],
    ['Delivered as recommendations',len(delivered),'Postings that stood in a finished Shortlist file ('+str(len(stored('recommended','at')))+') or Qualified_outside_window file ('+str(len(stored('recommended_undated','at')))+').'],
    ['New without a date',len(undated),'First seen inside the window, but the source gives no usable publication date. They are not counted as recent.'],
    ['Reposted',len(reposts),'On the board before the date the portal now shows, or back after removal.'],
    ['Unknown location',len(unknown),'Listed postings with no evidence for or against a US location.'],
    ['Detail samples',len(samples),'One known page per employer. Sample titles and locations use the reviewed workbook. No whole-board status inferred.'],
    ['Production sign-off',0,'This report does not certify unattended reliability. Review validation outputs and successive live runs.']],48)
res=[]
for i,c in cfg.items():
    if not c['status'].startswith(('Full','Partial')):continue
    a=[r for r in allrows if r['i']==i];v=[r for r in us if r['i']==i]
    scope='Feed' if c['feed'] else 'Full board' if any(r['i']==i and r['scope']=='board' for r in runs) else 'Partial list' if any(r['i']==i and r['scope']=='partial' for r in runs) else ('Detail only' if a else 'No read')
    why=c['review'] or (c['status']+'. Explicit first publication per posting' if i==80 else 'Created time excluded. Posting ID only' if i==63 else 'Whole board read' if scope=='Full board' else c['note'] or 'Count differed from the portal' if scope=='Partial list' else 'Known page only. Discovery unproven')
    if not a:why='No stored observations for this employer'
    cand_n=d.execute('select count(*) from candidates where i=?',(i,)).fetchone()[0]
    if i==13 and d.execute('select count(*) from candidates where i=13 and first_seen is null').fetchone()[0]==40:why+=' • 2 pages of 20 links, no overlap'
    elif cand_n and not c['feed']:why+=f' • {cand_n} discovery links'
    res.append([c['name'],c['platform'],c['cohort'],scope,sum(r['i']==i for r in runs),len(a),len(v) if scope in ('Feed','Full board','Partial list') else None,
      sum(bool(r['req']) for r in a),sum(bool(r['description']) for r in a),sum(bool(r['apply']) for r in a),
      sum(bool(r['original']) for r in a),sum(bool(r['updated']) for r in a),', '.join(sorted({f for r in a for f in json.loads(r['dates'] or '{}')})) or (a[0]['date_label'] if a else ''),
      ', '.join(f'{k}: {n}' for k,n in sorted(Counter(r['date_class'] for r in a if r['date_class']).items())),'Feed IDs' if c['feed'] and a else 'Board IDs' if scope in ('Full board','Partial list') else 'Link pilot' if cand_n and a else 'Unproven',why,c['feed'] or c['sample']])
tab('Employer tests','02    |    Retrieval evidence by employer','Field counts cover stored rows, including international listings. Body means content present. A captured application route may require login. No application was started.',
    ['Pilot employer','Platform','Prior class','Scope','Reads','Stored','US listed','Req IDs','Bodies','Apply routes','Original times','Updates','Date evidence','Date classes','Tracking','Qualification','Source'],[30,22,25,15,10,10,12,10,10,11,12,12,31,16,16,40,15],res,64)
def source_dates(x):return '\n'.join(f'{k}: {v}' for k,v in json.loads(x['dates'] or '{}').items()) or x['date_label']
def jobs(name,rows,hint):
    tab(name,name+'    /    '+str(len(rows))+' records',hint,
        ['Company','Title','Location','Job','Apply route','JobScout ID','Official requisition ID','Official posting ID','Identifier source','Identifier confidence','Posted day','Posted time New York','Date class','Date basis','Confidence','Source dates','Date note','Updated UTC','First seen UTC','Last seen UTC','Status','Event','Location result','Location evidence','Hiring entity','Relation to H-1B employer','Review','Employment','Arrangement',*(f.replace('_',' ').capitalize() for f in FIELDS),'Description / page text'],
        [25,39,36,14,14,26,18,23,24,24,13,24,30,24,12,38,38,23,23,23,15,16,18,38,30,38,38,16,16,*[38]*len(FIELDS),85],
        [[x['company'],x['title'],x['location'],x['detail'],x['apply'],x['pid'],x['req'],x['official_id'],x['id_source'] or 'Stored before sources were recorded',x['id_confidence'],x['posted_day'],et(x['posted_clock']),f"{x['date_class']} {CLASSES[x['date_class']]}" if x['date_class'] else 'Not classified',x['date_basis'],x['confidence'],source_dates(x),x['date_note'],fmt(x['updated']),fmt(x['first_seen']),fmt(x['last_seen']),x['status'],x['event'],x['geo'],x['geo_evidence'],x['entity'],x['relation'],x['review'],x['employment'],x['arrangement'],*('\n'.join(derived.get((x['i'],x['pid']),{}).get(f,())) for f in FIELDS),x['description']] for x in rows],65)
jobs('Newly discovered',today,'Recent postings listed for the first time in this run, before any comparison with the resume. Window '+span+'. The derived columns quote the description, and an empty cell means not stated.')
jobs('Recent Postings',hot,'Window '+span+'. Class 3 comes from a label such as Posted Yesterday, so it has a day and no time. Includes jobs listed by an earlier run.')
by_id={(r['i'],r['pid']):r for r in us};fresh={(r['i'],r['pid']) for r in hot}
shown=[(m,by_id[m['i'],m['pid']],json.loads(m['result'])) for m in matches if (m['i'],m['pid']) in by_id]
shown=[(m,r,x) for m,r,x in shown if wanted(r['title']) or (m['score'] or 0)>=70 and m['outcome']!='rejected']
tab('Matching','Comparison with the resume    /    '+str(len(shown))+' records','Titles on the list in matching.json, and any other job with 70 points or more. Qualified jobs from the date window enter the Shortlist file, all others the Qualified_outside_window file. Review means that a mandatory point could not be confirmed.',
    ['Outcome','Score','Company','Title','Location','Posted day','In date window','Delivered (New York day)','Mandatory points failed or unconfirmed','Score by part','Check yourself','H-1B evidence','Job'],[17,9,26,38,28,13,12,22,70,80,50,60,14],
    [[m['outcome'],m['score'],r['entity'] or r['company'],r['title'],r['location'],r['posted_day'] or 'Not proven','Yes' if (m['i'],m['pid']) in fresh else 'No',fmt(delivered.get((m['i'],m['pid']))),'\n'.join(x['problems']),'\n'.join(x['reasons']),'\n'.join(x['notes']),sponsorship(r,x['stated']),r['detail']] for m,r,x in shown],110)
jobs('New without date',undated,'First seen in this window. The source shows no usable publication date, so these may be older than they look.')
jobs('Reposts',reposts,'The portal date is later than the first sighting, or the posting returned after removal. Not part of Recent Postings.')
if os.getenv('SCOUT_STRICT'):
    jobs('Strict 24h',[r for r in us if strict(r,end)],'Optional. Exact original publication times in the 24 hours before '+et(end.isoformat())+'.')
jobs('US postings',us,'Full feed description text is in the last column. Expand the cell to read. Blank application links mean no separate verified route.')
jobs('Held for review',[r for r in allrows if r['us'] and r['review'] and r['status']=='listed'],'Listed US postings kept out of the other sheets until the reason in Review is resolved.')
jobs('Unknown location',unknown,'No US or foreign country could be established. Add a verified entry to locations.json to release a known site.')
jobs('Page samples',samples,'Known detail pages only. Page text includes navigation and may contain placeholders. Source labels are preserved without assuming an original date.')
tab('Groups','Requisition groups    /    US postings','The fallback key uses posting ID where requisite identifiers are missing. Review multi-title groups.',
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
    ['Employer','JobScout ID','Observed UTC','Event','Current title','Link'],[32,40,30,22,60,16],
    [[cfg[r['i']]['name'],r['pid'],r['observed'],r['event'],r['title'],r['detail']] for r in query("select e.*,j.title,j.detail from events e join jobs j using(i,pid) where e.event not in ('existing','baseline') order by e.observed desc")])
w.close()
