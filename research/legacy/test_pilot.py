"""Offline regression checks. These do not make network calls."""
import json
from pilot import *
def run():
    end=clock("2026-12-13T15:00:00Z")
    assert recent("2026-12-12T15:00:00Z",end) is False
    assert recent("2026-12-12T10:00:01-05:00",end) is True
    assert recent("2026-12-13T15:00:00Z",end) is True
    for bad in [None,"2026-12-13","2026-12-12T10:20:11","2026-12-13T15:00:01Z","Yesterday"]:
        assert recent(bad,end) is None
    # Selected facts transcribed from the two updated-only records
    g=feed("Greenhouse",dict(jobs=[dict(id=i,title=t,location=dict(name='Chicago, Illinois, United States'),
        first_published='2026-12-02T16:31:'+sec+'-05:00',updated_at='2026-12-12T14:17:37-05:00',
        requisition_id='P-12363') for i,t,sec in [(8438702,'Account Executive II','46'),(8275333,'Account Executive III','44')]]),end)
    assert all(recent(j['updated'],end) and j['within_24h'] is False and not j['unique_us_req'] for j in g)
    l=feed('Lever',[dict(id='e776b009-9ef1-4313-9afe-010da2c8a318',country='US',categories=dict(location='Germantown, MD'),createdAt=1796326367228)],end)
    assert l[0]['explicit_us'] and l[0]['within_24h'] is None
    assert not feed('SmartRecruiters',{'content':[]},end)
    old=feed('SmartRecruiters',dict(id=80603514,active=True,releasedDate='2014-12-31T12:42:25.000Z',location=dict(country='us')),end)
    assert old[0]['within_24h'] is None
    samples=json.loads((ROOT/'samples.json').read_text())
    # Normalized fragments reconstructed from observation fields, not independent raw pages
    counts=Counter()
    for i,(title,place,identifier,date,url,apply,note) in samples.items():
        p=CONFIG[str(int(i)+2)]['platform']
        if p not in PATHS:continue
        x=rendered(p,{'text':'','links':[(title,url)]})
        assert x['details']==[url],(p,url)
        counts[p]+=1
        if p=='Workday':
            x=rendered(p,dict(text='locations\n'+place+'\nposted on\n'+date+'\njob requisition id\n'+identifier,links=[['Apply',apply]]))
            assert x['id_candidate']==identifier and x['date_label']==date and x['apply_candidate']==apply
        if p=='ADP Workforce Now':
            x=rendered(p,dict(text=date+'\nRequisition ID: '+identifier))
            assert x['id_candidate']==identifier and x['date_label']==date
        if '/jobs/preview/' in url:
            x=rendered(p,dict(text='Job Identification\n'+identifier.split()[-1]+'\n'+date))
            assert x['id_candidate']==identifier.split()[-1] and x['within_24h'] is None
    print('Observed detail URL tests:',counts)
    print('Window, updates, duplicate IDs, missing dates and selected field checks passed.')
if __name__=='__main__':run()
