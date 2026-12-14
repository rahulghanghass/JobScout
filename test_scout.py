import unittest
from history import *

class Tests(unittest.TestCase):
    def setUp(self):
        self.d=db(':memory:')
        self.a=dict(posting_id='a',title='A',detail='https://example.invalid/a',explicit_us=True,company='Flexport',location='United States',requisition='r',description='original')
        self.b=dict(self.a,posting_id='b',requisition=None)
    def push(self,n,*rows):
        apply_batch(self.d,dict(i=80,time=f'2026-12-{n:02}T10:00:00Z',jobs=list(rows)))
    def row(self,pid='a'):
        return self.d.execute("select * from jobs where pid=?",(pid,)).fetchone()
    def test_history(self):
        self.push(1,self.a)
        self.assertEqual(self.row()['event'],'baseline')
        self.push(2,self.a,self.b)
        self.assertEqual(self.row()['event'],'existing')
        self.assertEqual(self.row('b')['event'],'new')
        self.push(3,dict(self.a,title='edited'))
        self.assertEqual(self.row()['event'],'modified')
        self.assertEqual(self.row('b')['status'],'missing')
        self.push(4,self.a)
        self.assertEqual(self.row('b')['status'],'removed')
        self.push(5,self.a,self.b)
        self.assertEqual(self.row('b')['event'],'potential repost')
        self.assertTrue(self.row('b')['first_seen'].startswith('2026-12-02'))
    def test_recovery(self):
        self.push(1,self.a)
        with self.assertRaises(ValueError):self.push(2,self.b,self.b)
        self.assertIsNone(self.row('b'))
        self.push(2,self.a)
        self.push(2,self.a)
        self.assertEqual(self.d.execute('select count(*) from events').fetchone()[0],2)
        with self.assertRaises(ValueError):self.push(3)
        self.assertEqual(self.row()['status'],'listed')
    def test_groups(self):
        self.push(1,self.a,dict(self.a,posting_id='c'))
        self.assertEqual(self.d.execute('select postings from vacancies').fetchone()[0],2)
        self.push(2,dict(self.a,posting_id='d'))
        self.assertEqual(self.row('d')['event'],'potential repost')
    def test_distinct_job_on_a_shared_requisition_is_new(self):
        b=dict(self.a,posting_id='b',title='B',first_published='2026-12-02T09:00:00Z')
        self.push(1,self.a)
        self.push(2,self.a,b)
        self.assertEqual((self.row('b')['event'],self.row('b')['review']),('new',''))
        self.assertTrue(strict(self.row('b'),clock('2026-12-02T10:00:00Z')))
        # The same requisition coming back under a new title after the old posting left is a possible repost.
        self.push(3,b,dict(self.a,posting_id='c',title='C',first_published='2026-12-03T09:00:00Z'))
        self.assertEqual(self.row('c')['event'],'potential repost')
        self.assertTrue(self.row('c')['reliability'].startswith('Potential repost'))
        self.assertFalse(strict(self.row('c'),clock('2026-12-03T10:00:00Z')))
    def test_timing(self):
        end=clock('2026-12-13T10:00:00Z')
        for stamp,want in [('2026-12-12T10:00:00Z',False),('2026-12-13T05:00:00-05:00',True),
                           ('2026-12-13T11:00:00Z',False),('2026-12-13',False),('2026-12-13T09:00:00',False)]:
            self.assertEqual(strict(dict(original=original(stamp,end),us=True,status='listed',review=''),end),want)
        self.push(1,dict(self.a,updated='2026-12-01T09:59:59Z'))
        self.assertFalse(strict(self.row(),clock('2026-12-01T10:00:00Z')))
    def test_mass_loss(self):
        rows=[dict(self.a,posting_id=str(n)) for n in range(14)]
        self.push(1,*rows)
        with self.assertRaises(ValueError):self.push(2,*rows[:6])
        self.assertEqual(self.d.execute('select count(*) from active_us').fetchone()[0],14)
    def test_partial(self):
        with self.assertRaises(ValueError):old_adapter(dict(i=80,time=now(),obj={'meta':{'total':1},'jobs':[]}))
    def test_browser(self):
        s=read('evidence.json')['samples'][0]
        apply_batch(self.d,s)
        with self.assertRaises(ValueError):apply_batch(self.d,dict(s,text='access denied',time=now()))
        self.assertEqual(self.d.execute("select count(*) from active_us").fetchone()[0],0)
    def test_captures(self):
        replay(self.d)
        replay(self.d)
        self.assertEqual(self.d.execute('select count(*) from active_us').fetchone()[0],129)
        self.assertEqual(self.d.execute("select count(*) from events where event='existing'").fetchone()[0],241)
        self.assertFalse(self.d.execute("select * from jobs where i=63 and original is not null").fetchone())
if __name__=='__main__':unittest.main()
