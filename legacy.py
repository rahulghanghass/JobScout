"""Read-only pilot adapters. See README.md. Python 3.11+."""
import argparse, json, html, re
from datetime import datetime, timezone, timedelta
from collections import Counter
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlsplit
from html.parser import HTMLParser

ROOT=Path(__file__).resolve().parent
def clock(s):
    if not s or not isinstance(s,str): return None
    try:
        v=datetime.fromisoformat(s)
        return v.astimezone(timezone.utc) if v.tzinfo and 'T' in s else None
    except (ValueError,OverflowError): return None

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
        result.append(dict(posting_id=str(j.get('id') or ''),title=title,company=company,location=place,explicit_us=us,
            requisition=req,description=desc,detail=url,apply=apply,first_published=first,updated=j.get('updated_at'),
            created=j.get('createdAt'),released=j.get('releasedDate'),reference=j.get('refNumber'),
            active_flag=j.get('active'),within_24h=recent(first,end)))
    counts=Counter(x['requisition'] for x in result if x['explicit_us'] and x['requisition'])
    for x in result:
        x['unique_us_req']=bool(x['explicit_us'] and x['requisition'] and counts[x['requisition']]==1)
    return result
