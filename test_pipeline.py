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
    def test_robots_and_affiliation(self):
        from browser import parse_robots_txt,robots_allowed,affiliation_check
        # Missouri State Disallow: / blocks our user-agent even though Googlebot/Twitterbot are allowed.
        msu=parse_robots_txt("User-Agent: *\nDisallow: /\nUser-agent: Twitterbot\nAllow: /postings\n")
        self.assertFalse(robots_allowed(msu,cfg[66]['sample']))
        # UKG Pro wildcard Allow: */JobBoard/ beats Disallow: /, while Disallow: */AnonymousSessionCheck blocks session probe.
        ukg=parse_robots_txt("User-agent: *\nDisallow: /\nAllow: */JobBoard/\nDisallow: */JobBoard/*/AnonymousSessionCheck\n")
        self.assertTrue(robots_allowed(ukg,cfg[67]['sample']))
        self.assertFalse(robots_allowed(ukg,'https://polyplex.rec.pro.ukg.net/POL1501POLYP/JobBoard/14cf/AnonymousSessionCheck'))
        self.assertEqual(parse_robots_txt("User-agent: *\nAllow: /\ncrawl-delay: 5\n")['crawl_delay'],5.0)
        # Neither a blank agent nor a fragment of our name is our group.
        for agent in ('','job'):
            pol=parse_robots_txt(f"User-agent: {agent}\nAllow: /\n\nUser-agent: *\nDisallow: /\n")
            self.assertFalse(robots_allowed(pol,'https://example.invalid/x'))
        s30=next(x for x in read('evidence.json')['samples'] if x['i']==30)
        self.assertTrue(affiliation_check(cfg[30],s30['text'])['group_review_locked'])
    def test_poisoned_fields_are_quarantined_not_left_pending(self):
        import os,subprocess,sys,tempfile
        from pathlib import Path
        good=old_adapter(next(x for x in read('first.json') if x['i']==63))
        with tempfile.TemporaryDirectory() as tmp:
            env=dict(os.environ,SCOUT_DB=str(Path(tmp)/'t.sqlite'),PYTHONUTF8='1')
            def push(**change):
                batch=dict(good,jobs=[dict(good['jobs'][0],**change)]+good['jobs'][1:])
                return subprocess.run([sys.executable,'history.py','stdin'],input=json.dumps(batch),text=True,capture_output=True,env=env).returncode
            self.assertEqual(push(title={'x':1}),3)
            # An out-of-range clock is only an unknown time.
            self.assertEqual(push(updated='0001-01-01T00:00:00+05:00'),0)
            env['SCOUT_DB']=tmp
            self.assertEqual(push(),1,'an unusable database must leave the batch pending')
    def test_baseline_database_needs_an_explicit_path(self):
        import os
        with patch.dict(os.environ):
            os.environ.pop('SCOUT_DB',None)
            with self.assertRaises(SystemExit):db()
    def test_older_database_is_upgraded(self):
        import shutil,tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path=shutil.copy('history.sqlite',Path(tmp)/'old.sqlite')
            db(path).close()
            d=db(path)
            self.assertEqual(d.execute('select count(*),count(arrangement) from active_us').fetchone()[:],(117,0))
            self.assertEqual(d.execute('pragma integrity_check').fetchone()[0],'ok')
            d.close()

class Boards(unittest.TestCase):
    """Whole-board scans. Employer 18 is a Workday site with no feed."""
    def setUp(self):
        self.d=db(':memory:')
        self.addCleanup(self.d.close)
    def job(self,pid,**kw):
        return dict(dict(posting_id=pid,title='T'+pid,company=None,detail='https://williammary.wd12.myworkdayjobs.com/WM/job/x_'+pid,
            description=None,location=None,explicit_us=None,requisition=None,apply=None),**kw)
    def read(self,pid,**kw):
        return self.job(pid,**dict(dict(description='<p>a &lt;b&gt; c</p>',location='Williamsburg',explicit_us=True,requisition='R'+pid,
            date_label='Workday startDate 2026-12-01',employment_type='Full time',work_arrangement='Hybrid'),**kw))
    def push(self,day,*jobs,total=None,hour=10):
        apply_batch(self.d,dict(i=18,time=f'2026-12-{day:02}T{hour:02}:00:00Z',jobs=list(jobs),
            board=dict(declared_total=len(jobs) if total is None else total,pages=1)))
    def row(self,pid):
        return self.d.execute('select * from jobs where i=18 and pid=?',(pid,)).fetchone()
    def test_unread_details_keep_stored_values(self):
        self.push(1,self.read('a'),self.job('b'))
        self.assertEqual([r['pid'] for r in self.d.execute('select * from active_us')],['a'])
        self.push(2,self.job('a'),self.read('b'))
        a,b=self.row('a'),self.row('b')
        self.assertEqual((a['event'],a['description'],a['us'],a['req'],a['employment'],a['arrangement']),
            ('existing','a <b> c',1,'Ra','Full time','Hybrid'))
        self.assertEqual((b['event'],b['us']),('existing',1),'a first description is not an edit')
        self.push(3,self.read('a',description='new duties'),self.job('b',title='renamed'))
        self.assertEqual((self.row('a')['event'],self.row('b')['event']),('modified','modified'))
        self.assertIsNone(self.row('a')['original'])
    def test_partial_or_foreign_boards_change_nothing(self):
        self.push(1,self.read('a'),self.read('b'))
        with self.assertRaises(ValueError):self.push(2,self.read('a'),total=2)
        with self.assertRaises(ValueError):self.push(2,self.read('a',detail='https://example.invalid/job/x_a'))
        self.assertEqual(self.d.execute("select count(*) from active_us").fetchone()[0],2)
        self.assertEqual(self.d.execute("select count(*) from runs").fetchone()[0],1)
        self.assertEqual(self.d.execute("select status,declared_total from board_scans").fetchone()[:],('complete_board_count_matched',2))
    def test_a_whole_board_with_a_slightly_wrong_count_removes_nothing(self):
        def partial(day,total,*jobs):
            apply_batch(self.d,dict(i=18,time=f'2026-12-{day:02}T10:00:00Z',jobs=list(jobs),board=dict(declared_total=total,pages=1,partial=True)))
        jobs=[self.job(str(n)) for n in range(20)]
        self.push(1,*jobs)
        partial(2,20,*jobs[1:19],self.job('new'))
        partial(4,20,*jobs[1:19],self.job('new'))
        self.assertEqual(self.d.execute("select count(*),sum(misses) from jobs where status='listed'").fetchone()[:],(21,0))
        self.assertEqual(self.d.execute("select event from events where pid='new'").fetchone()[0],'new')
        self.assertEqual(self.d.execute("select status from board_scans order by observed desc").fetchone()[0],'partial_list')
        with self.assertRaises(ValueError):partial(5,20,*jobs[:18])
        # The next clean read compares with the partial one and may count misses again.
        self.push(6,*jobs[1:19],self.job('later'))
        self.assertEqual((self.row('later')['event'],self.row('0')['status'],self.row('0')['misses']),('new','missing',1))
    def test_removal_needs_two_misses_and_a_day(self):
        self.push(1,self.read('a'),self.read('b'))
        self.push(1,self.read('a'),hour=11)
        self.push(1,self.read('a'),hour=12)
        self.assertEqual(self.row('b')['status'],'missing')
        self.push(2,self.read('a'),hour=12)
        self.assertEqual(self.row('b')['status'],'removed')
    def test_detail_probe_is_not_a_board_baseline(self):
        sample=next(x for x in read('evidence.json')['samples'] if x['i']==18)
        apply_batch(self.d,dict(sample,time='2026-12-01T01:00:00Z'))
        self.push(1,self.read('a'),self.read('b'))
        self.assertEqual(self.row('a')['event'],'baseline')
        self.push(3,self.read('a'),self.read('b'))
        self.push(5,self.read('a'),self.read('b'))
        self.assertEqual(self.row(cfg[18]['identifier'])['status'],'detail only')
    def test_operator_can_accept_a_real_mass_loss(self):
        import os
        jobs=[self.read(str(n)) for n in range(12)]
        self.push(1,*jobs)
        with self.assertRaises(ValueError):self.push(2,*jobs[:5])
        with patch.dict(os.environ,SCOUT_ACCEPT_LOSS='18'):self.push(2,*jobs[:5])
        self.assertEqual(self.d.execute("select count(*) from jobs where status='missing'").fetchone()[0],7)

class Reports(unittest.TestCase):
    def test_eastern_daylight_saving_boundaries(self):
        from history import eastern
        for utc,want in [('2026-03-08T06:59:00Z','01:59 EST'),('2026-03-08T07:00:00Z','03:00 EDT'),
                         ('2026-11-01T05:59:00Z','01:59 EDT'),('2026-11-01T06:00:00Z','01:00 EST'),
                         ('2027-03-14T07:00:00Z','03:00 EDT'),('2026-12-31T23:30:00Z','18:30 EST')]:
            self.assertEqual(eastern(clock(utc)).strftime('%H:%M %Z'),want)
    def test_strict_window_is_24_elapsed_hours_across_a_clock_change(self):
        end=clock('2026-11-01T12:00:00-05:00')
        row=lambda s:dict(original=s,us=1,status='listed',review='')
        self.assertTrue(strict(row('2026-10-31T13:00:01-04:00'),end))
        self.assertFalse(strict(row('2026-10-31T13:00:00-04:00'),end))
    def test_strict_output_keeps_every_title_of_a_requisition(self):
        import os,subprocess,sys,tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            env=dict(os.environ,SCOUT_DB=str(Path(tmp)/'h.sqlite'),PYTHONUTF8='1')
            v=dict(posting_id='a',company='Flexport',title='x',detail='https://example.invalid/a',location='United States',
                description='d',requisition='r',explicit_us=True,first_published='2026-12-13T09:30:00Z')
            d=db(env['SCOUT_DB']); apply_batch(d,dict(i=80,time='2026-12-13T10:00:00Z',
                jobs=[v,dict(v,posting_id='b',title='y'),dict(v,posting_id='c')])); d.close()
            r=subprocess.run([sys.executable,'history.py','strict','2026-12-13T10:00:00+00:00'],env=env,capture_output=True,text=True)
            rows=[json.loads(x) for x in r.stdout.splitlines()]
            self.assertEqual(sorted(x['title'] for x in rows),['x','y'],r.stderr)
            self.assertEqual(rows[0]['original_eastern'],'2026-12-13T04:30:00-05:00')
    def test_workbook_has_failures_held_rows_and_long_text(self):
        import os,subprocess,sys,tempfile,zipfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            t=Path(tmp); env=dict(os.environ,SCOUT_DB=str(t/'h.sqlite'),SCOUT_QUEUE=str(t/'q.db'),SCOUT_REPORT=str(t/'r.xlsx'),PYTHONUTF8='1')
            v=dict(posting_id='a',company='Flexport',title='x',detail='https://example.invalid/a',location='United States',
                description='start '+'y'*40000,explicit_us=True,first_published='2026-12-13T09:30:00Z')
            d=db(env['SCOUT_DB']); apply_batch(d,dict(i=80,time='2026-12-13T10:00:00Z',jobs=[v,dict(v,posting_id='b',company='Other')])); d.close()
            q=sqlite3.connect(env['SCOUT_QUEUE']); q.execute('create table failures(run,i,at,error)')
            q.execute("insert into failures values('r1',13,'2026-12-13T10:00:00Z','HTTP 429 blocked')"); q.commit(); q.close()
            r=subprocess.run([sys.executable,'report.py'],env=env,capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr)
            with zipfile.ZipFile(env['SCOUT_REPORT']) as z:
                text=z.read('xl/sharedStrings.xml').decode()
                sheets=z.read('xl/workbook.xml').decode()
            for want in ('HTTP 429 blocked','2026-12-13 04:30 EST','Review board identity','start yyy','1 Verified original publication timestamp'):self.assertIn(want,text)
            for want in ('Newly discovered','Matching','Recent Postings','New without date','Reposts','Unknown location','Held for review'):self.assertIn(f'name="{want}"',sheets)
            self.assertNotIn('Strict 24h',sheets)
            r=subprocess.run([sys.executable,'report.py'],env=dict(env,SCOUT_STRICT='1'),capture_output=True,text=True)
            with zipfile.ZipFile(env['SCOUT_REPORT']) as z:self.assertIn('name="Strict 24h"',z.read('xl/workbook.xml').decode(),r.stderr)
    def test_coverage_workbook_shows_every_employer_and_real_results(self):
        import os,tempfile,zipfile,coverage
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            t=Path(tmp); out=str(t/'c.xlsx')
            with patch.dict(os.environ,SCOUT_DB=str(t/'h.sqlite'),SCOUT_QUEUE=str(t/'q.db')):
                d=db(); apply_batch(d,old_adapter(read('first.json')[0])); d.close()
                with sqlite3.connect(t/'q.db') as q:
                    q.execute('create table failures(run,i,at,error)')
                    q.executemany('insert into failures values(?,?,?,?)',[('r',13,'2026-12-14T00:00:00Z','HTTP 429'),('r',80,'2026-01-01T00:00:00Z','old failure')])
                q.close()
                last,jobs,failed=coverage.collected()
                coverage.main(out)
            i=read('first.json')[0]['i']
            self.assertEqual((list(last),jobs[i]['stored'],set(failed)),([i],last[i]['count'],{13,80}))
            with zipfile.ZipFile(out) as z:text=z.read('xl/sharedStrings.xml').decode()
            for c in cfg.values():self.assertIn(c['name'].replace('&','&amp;'),text)
            self.assertIn('Refused or failed',text)
