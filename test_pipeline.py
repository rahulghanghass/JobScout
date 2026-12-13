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
