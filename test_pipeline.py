"""Controlled regression tests. No network or real job mutations."""
import unittest, io, json, sqlite3
from urllib.error import HTTPError
from unittest.mock import patch
from history import cfg,validate_config,apply_batch,db,read,old_adapter,strict,clock
from reference import fetch
from compare import index

class Pipeline(unittest.TestCase):
    def test_no_expansion(self):
        with self.assertRaises(ValueError):
            validate_config([*cfg.values(),dict(cfg[80],i=100)])
        with self.assertRaises(ValueError):
            validate_config([dict(c,feed='https://example.invalid') if c['i']==63 else c for c in cfg.values()])
    def test_do_not_retry_limits(self):
        for code in (401,403,429):
            with patch('reference.build_opener') as op,patch('reference.time.sleep'):
                op.return_value.open.side_effect=HTTPError('https://example.invalid',code,'blocked',{},None)
                with self.assertRaises(HTTPError):fetch(cfg[80])
                self.assertEqual(op.return_value.open.call_count,1)
    def test_backoff(self):
        with patch('reference.build_opener') as op,patch('reference.time.sleep') as wait:
            op.return_value.open.side_effect=HTTPError('https://example.invalid',503,'temporary',{},None)
            with self.assertRaises(HTTPError):fetch(cfg[80])
            self.assertEqual(op.return_value.open.call_count,3)
            self.assertEqual([x.args[0] for x in wait.call_args_list if x.args[0]>=4],[4,8])
    def test_anomalous_publication_clock(self):
        d=db(':memory:')
        v=dict(posting_id='a',company='Flexport',title='x',detail='https://example.invalid/test',location='United States',
               description='body',explicit_us=True,first_published='2026-12-12T18:00:00Z')
        apply_batch(d,dict(i=80,jobs=[v],time='2026-12-13T08:00:00Z'))
        apply_batch(d,dict(i=80,jobs=[dict(v,first_published='2026-12-13T09:00:00Z')],time='2026-12-13T10:00:00Z'))
        x=d.execute('select * from jobs').fetchone()
        self.assertTrue(x['review'])
        self.assertFalse(strict(x,clock('2026-12-13T10:00:00Z')))
        d.close()
    def test_raw_feed_parity_contract(self):
        items=index([old_adapter(s) for s in read('first.json')])
        self.assertEqual(len(items),241)
        self.assertEqual(len(next(iter(items.values()))),10)
        self.assertEqual(sum(bool(x['apply']) for x in items.values()),14)
    def test_scope_and_clock(self):
        d=db(':memory:')
        x=old_adapter(read('first.json')[0])
        apply_batch(d,x)
        with self.assertRaises(ValueError):apply_batch(d,dict(x,time='2026-01-01T00:00:00Z'))
        self.assertEqual(d.execute('select count(*) from runs').fetchone()[0],1)
        d.close()
    def test_stdin_rejection_exit_code_and_no_false_removals(self):
        import os,subprocess,sys,tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            dbp=str(Path(tmp)/'t.sqlite')
            env=dict(os.environ,SCOUT_DB=dbp,PYTHONUTF8='1')
            good=old_adapter(next(x for x in read('first.json') if x['i']==80))
            r1=subprocess.run([sys.executable,'history.py','stdin'],input=json.dumps(good),text=True,capture_output=True,env=env)
            self.assertEqual(r1.returncode,0,r1.stderr)
            bad=dict(i=80,time='2026-12-14T00:00:00Z',jobs=good['jobs'][:2])
            r2=subprocess.run([sys.executable,'history.py','stdin'],input=json.dumps(bad),text=True,capture_output=True,env=env)
            self.assertEqual(r2.returncode,3)
            self.assertIn('rejected:',r2.stderr)
            r3=subprocess.run([sys.executable,'history.py','stdin'],input='not-json',text=True,capture_output=True,env=env)
            self.assertEqual(r3.returncode,3)
            from contextlib import closing
            with closing(sqlite3.connect(dbp)) as c:
                self.assertEqual(c.execute("select count(*) from jobs where status='listed' and misses=0").fetchone()[0],227)
    def test_robots_and_generalized_board_discovery(self):
        from browser import (parse_robots_txt,robots_allowed,filter_board_links,extract_posting_key,
                             parse_declared_total,page_signature,classify_discovery_status,affiliation_check)
        # Missouri State Disallow: / blocks our user-agent even though Googlebot/Twitterbot are allowed.
        msu=parse_robots_txt("User-Agent: *\nDisallow: /\nUser-agent: Twitterbot\nAllow: /postings\n")
        self.assertFalse(robots_allowed(msu,cfg[66]['sample']))
        # UKG Pro wildcard Allow: */JobBoard/ beats Disallow: /, while Disallow: */AnonymousSessionCheck blocks session probe.
        ukg=parse_robots_txt("User-agent: *\nDisallow: /\nAllow: */JobBoard/\nDisallow: */JobBoard/*/AnonymousSessionCheck\n")
        self.assertTrue(robots_allowed(ukg,cfg[67]['sample']))
        self.assertFalse(robots_allowed(ukg,'https://polyplex.rec.pro.ukg.net/POL1501POLYP/JobBoard/14cf/AnonymousSessionCheck'))
        # Crawl-delay parsing (Demant 5s, UNM 10s).
        self.assertEqual(parse_robots_txt("User-agent: *\nAllow: /\ncrawl-delay: 5\n")['crawl_delay'],5.0)
        # Workday, Oracle and iCIMS key/link filtering.
        self.assertEqual(extract_posting_key('Workday',cfg[18]['sample']),'JR102261-1')
        self.assertEqual(extract_posting_key('Oracle Recruiting Cloud',cfg[8]['sample']),'2455')
        self.assertEqual(extract_posting_key('Oracle Recruiting Cloud',cfg[68]['sample']),'2438323')
        self.assertEqual(extract_posting_key('iCIMS',cfg[31]['sample']+'?in_iframe=1'),'10629')
        icims_links=filter_board_links(cfg[31],[
            'https://staffemployment-stthomas.icims.com/jobs/10629/senior-financial-aid-counselor/job?in_iframe=1',
            'https://staffemployment-stthomas.icims.com/jobs/login?loginOnly=1',
            'https://staffemployment-stthomas.icims.com/jobs/search?ss=1',
            'https://evil.example.invalid/jobs/99999/x/job',
        ])
        self.assertEqual(icims_links,['https://staffemployment-stthomas.icims.com/jobs/10629/senior-financial-aid-counselor/job'])
        self.assertEqual(parse_declared_total('Workday','58 JOBS FOUND'),58)
        self.assertEqual(parse_declared_total('iCIMS','Showing 1 - 20 of 53'),53)
        self.assertIsNone(parse_declared_total('iCIMS','ID 13481 Positions Product Manager'))
        self.assertEqual(classify_discovery_status(53,20),'partial_board_sample')
        self.assertEqual(classify_discovery_status(12,12),'complete_board_count_matched')
        # Partial scans across Oracle/iCIMS/Workday never trigger removal logic or enter active_us, and duplicate page signatures fail.
        d=db(':memory:')
        s8=next(x for x in read('evidence.json')['samples'] if x['i']==8)
        u1,u2='https://tulane-ibqejb.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/jobs/preview/2455','https://tulane-ibqejb.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/2456'
        sig1=page_signature('Oracle Recruiting Cloud',[u1,u2])
        apply_batch(d,dict(s8,time='2026-12-13T20:00:00Z',pages=[[u1,u2]],
            discovery=dict(source_status='partial_board_sample',declared_total=80,posting_keys=['2455','2456'],page_signatures=[sig1])))
        # Second partial scan sees only u1; u2 must NOT be removed and jobs row stays 'detail only' outside active_us.
        sig_only1=page_signature('Oracle Recruiting Cloud',[u1])
        apply_batch(d,dict(s8,time='2026-12-13T21:00:00Z',pages=[[u1]],
            discovery=dict(source_status='partial_board_sample',declared_total=80,posting_keys=['2455'],page_signatures=[sig_only1])))
        self.assertEqual(d.execute('select count(*) from candidates where i=8').fetchone()[0],2)
        self.assertEqual(d.execute('select count(*) from board_scans where i=8').fetchone()[0],2)
        self.assertEqual(d.execute('select count(*) from active_us').fetchone()[0],0)
        self.assertEqual(d.execute("select status from jobs where i=8").fetchone()[0],'detail only')
        # Duplicate page signature is rejected.
        with self.assertRaises(ValueError):
            apply_batch(d,dict(s8,time='2026-12-13T22:00:00Z',pages=[[u1],[u1]],
                discovery=dict(source_status='partial_board_sample',declared_total=80,posting_keys=['2455'],page_signatures=[sig_only1,sig_only1])))
        # Group board affiliation flag stays locked under review.
        s30=next(x for x in read('evidence.json')['samples'] if x['i']==30)
        aff=affiliation_check(cfg[30],s30['text'])
        self.assertTrue(aff['group_review_locked'])
        d.close()
