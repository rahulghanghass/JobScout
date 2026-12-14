"""Calendar window, date evidence, locations, hiring entities, shortlist and database upgrade."""
import copy, json, os, sqlite3, tempfile, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
import history
from history import apply_batch, db, recent_rows, update_shortlist, validate_config, read
from rules import NY, eastern, geography, hiring, infer, learn, publication, read_date, recent, window


def ny(*parts):
    return datetime(*parts, tzinfo=NY)


NOW = ny(2026, 12, 13, 19, 30)


def is_recent(field, raw, end=NOW, seen=None, **extra):
    return recent(publication([[field, raw]], seen or end, **extra), end)


class Window(unittest.TestCase):
    def test_runs_from_previous_midnight_to_now(self):
        self.assertEqual(window(NOW), (ny(2026, 12, 12), NOW))
        # Month end, leap day and year end.
        for end, first in [(ny(2027, 1, 1, 8), ny(2026, 12, 31)), (ny(2026, 12, 1, 8), ny(2026, 11, 30)), (ny(2028, 3, 1, 8), ny(2028, 2, 29))]:
            self.assertEqual(window(end)[0], first)
        # 02:00 UTC is still the evening before in New York.
        self.assertEqual(window(datetime(2026, 12, 14, 2, tzinfo=timezone.utc))[0], ny(2026, 12, 12))

    def test_daylight_saving(self):
        length = lambda end: window(end)[1] - window(end)[0]
        # 8 March 2026 has 23 hours in New York and 1 November 2026 has 25.
        self.assertEqual(length(ny(2026, 3, 9)), timedelta(hours=23))
        self.assertEqual(length(ny(2026, 11, 2)), timedelta(hours=25))
        self.assertEqual(eastern(datetime(2026, 11, 1, 5, 30, tzinfo=timezone.utc)).strftime('%H:%M %Z'), '01:30 EDT')
        self.assertEqual(eastern(datetime(2026, 11, 1, 6, 30, tzinfo=timezone.utc)).strftime('%H:%M %Z'), '01:30 EST')
        self.assertTrue(is_recent('greenhouse.first_published', '2026-03-08T00:30:00-05:00', ny(2026, 3, 9, 1)))
        self.assertFalse(is_recent('greenhouse.first_published', '2026-03-07T23:59:59-05:00', ny(2026, 3, 9, 1)))

    def test_exact_boundaries(self):
        clock = 'greenhouse.first_published'
        for raw, want in [('2026-12-11T23:59:59-05:00', False), ('2026-12-12T00:00:01-05:00', True), ('2026-12-13T19:30:00-05:00', True),
                          ('2026-12-13T19:30:01-05:00', False), ('2026-12-14T00:30:00Z', True), ('2026-12-12T04:59:59Z', False)]:
            self.assertEqual(is_recent(clock, raw), want, raw)


class Dates(unittest.TestCase):
    def test_labels(self):
        for raw, want in [('Posted Today', True), ('Posted Yesterday', True), ('Posted 1 Day Ago', True), ('1 Day Ago', True),
                          ('Posted 2 Days Ago', False), ('Posted 30+ Days Ago', False), ('Recently', False), ('', False)]:
            self.assertEqual(is_recent('workday.postedOn', raw), want, raw)
        p = publication([['workday.postedOn', 'Posted 1 Day Ago']], NOW)
        self.assertEqual((p['date_class'], p['posted_day'], p['posted_clock']), (3, '2026-12-12', None))
        # A label counts from the day it was read, not from the day of the report.
        self.assertFalse(is_recent('workday.postedOn', 'Posted Yesterday', seen=ny(2026, 12, 12, 9)))

    def test_plain_dates_get_no_time(self):
        for raw in ('2026-12-12', '2026-12-12T00:00:00+00:00', '2026-12-12T00:00:00.000+0000', 'Dec 12, 2026', '12-Dec-2026', '2026-12-12T05:00:00Z'):
            p = publication([['phenom.postedDate', raw]], NOW)
            self.assertEqual((p['date_class'], p['posted_day'], p['posted_clock']), (2, '2026-12-12', None), raw)
            self.assertTrue(recent(p, NOW))
        self.assertFalse(is_recent('taleo.PostingDate', 'Dec 11, 2026'))
        self.assertIsNone(read_date('12/11/2026', NOW), 'day and month order is not known')

    def test_only_an_original_publication_field_is_class_1(self):
        raw = '2026-12-13T09:00:00-05:00'
        self.assertEqual(publication([['greenhouse.first_published', raw]], NOW)['date_class'], 1)
        p = publication([['oracle.ExternalPostedStartDate', raw]], NOW)
        self.assertEqual((p['date_class'], p['basis']), (2, 'current posting start'))

    def test_an_explicit_time_beats_a_label(self):
        p = publication([['workday.postedOn', 'Posted Today'], ['oracle.ExternalPostedStartDate', '2026-12-12T22:00:00-05:00']], NOW)
        self.assertEqual((p['posted_day'], p['confidence']), ('2026-12-12', 'high'))

    def test_contradictions_future_and_refresh_dates_are_not_evidence(self):
        p = publication([['workday.postedOn', 'Posted Today'], ['workday.startDate', '2026-11-02']], NOW)
        self.assertEqual((p['date_class'], recent(p, NOW)), (7, False))
        self.assertIn('contradictory', p['date_note'])
        # "30+" is a lower bound and agrees with any older date.
        p = publication([['workday.postedOn', 'Posted 30+ Days Ago'], ['workday.startDate', '2026-02-02']], NOW)
        self.assertEqual((p['date_class'], p['posted_day']), (2, '2026-02-02'))
        for raw in ('2026-12-14', '2026-12-13T20:00:00-05:00'):
            p = publication([['oracle.PostedDate', raw]], NOW)
            self.assertEqual((p['date_class'], recent(p, NOW)), (7, False), raw)
        p = publication([['successfactors.datePosted', 'Sun Dec 13 08:00:00 UTC 2026']], NOW)
        self.assertEqual((p['date_class'], recent(p, NOW)), (7, False))

    def test_missing_dates(self):
        for event, want in [('new', 5), ('modified', 6), ('existing', 7), ('baseline', 7)]:
            p = publication([], NOW, event=event)
            self.assertEqual((p['date_class'], p['posted_day'], recent(p, NOW)), (want, None, False))
        self.assertEqual(publication([], NOW, event='existing', prior_class=5)['date_class'], 5)

    def test_a_date_after_the_first_sighting_is_a_repost(self):
        old = ny(2026, 11, 1, 9)
        self.assertEqual(publication([['workday.startDate', '2026-12-13']], NOW, first_seen=old)['date_class'], 4)
        self.assertEqual(publication([['workday.startDate', '2026-12-13']], NOW, event='returned')['date_class'], 4)


class Places(unittest.TestCase):
    def test_locations(self):
        for text, stated, want in [
            ('Dallas, Texas', None, 'US'), ('Skokie, IL, US, 60076', None, 'US'), ('Decatur, Alabama, United States', None, 'US'),
            ('Toronto, Ontario, Canada', None, 'International'), ('New Mexico, United States', None, 'US'), ('Remote', None, 'Unknown'),
            ('New York, New York; London, United Kingdom', None, 'US + international'), ('London, United Kingdom; Austin, Texas', True, 'US + international'),
            ('Bangalore, IN', None, 'Unknown'), ('Tbilisi, Georgia', None, 'Unknown'), ('Contact US about this job', None, 'Unknown'),
            ('Columbus Plant', True, 'US'), ('Columbus Plant', False, 'International'), (None, None, 'Unknown')]:
            self.assertEqual(geography(text, stated)[0], want, text)

    def test_a_mapped_name_counts_only_for_its_employer(self):
        kind, evidence = geography('Dallas Warehouse', None, history.places[80])
        self.assertEqual(kind, 'US')
        self.assertIn('Lewisville', evidence)
        self.assertIn('https://', evidence)
        self.assertEqual(geography('Dallas Warehouse', None)[0], 'Unknown')
        # A verified prefix covers every school behind it, whatever its name.
        self.assertEqual(geography('West Side-1 Canada Street (Mexico School)', None, history.places[81])[0], 'US')
        self.assertEqual(geography('Multiple Locations', None, history.places[81])[0], 'Unknown')

    def test_hiring_entity(self):
        c = dict(review='Verify', entities={'Global Montello Group Corp.': 'affiliate'})
        self.assertEqual(hiring(c, 'GLOBAL MONTELLO GROUP CORP'), ('affiliate', ''))
        self.assertEqual(hiring(c, '469g Global Montello Group Corp.'), ('affiliate', ''))
        self.assertEqual(hiring(c, '469g Global Montello Group Korea Corp.')[0], '')
        self.assertEqual(hiring(c, 'Someone Else LLC'), ('', 'Verify. Hiring entity: Someone Else LLC'))
        self.assertEqual(hiring(c, None), ('', 'Verify. Hiring entity: not read yet'))
        self.assertEqual(hiring(dict(review='Verify'), 'X'), ('', 'Verify'))
        # A board that names no company at all, and one that names hundreds of units of the parent.
        self.assertEqual(hiring(history.cfg[68], None), (history.cfg[68]['entities'][''], ''))
        self.assertEqual(hiring(history.cfg[47], '61000 SelectHealth Inc'), ('Original H-1B employer', ''))
        self.assertTrue(hiring(history.cfg[47], '10700 Revenue Cycle Organization')[0].startswith('Unit of Intermountain'))
        self.assertIn('not read yet', hiring(history.cfg[47], None)[1])

    def test_codes_that_prove_a_country_and_codes_that_do_not(self):
        for text, want in [('US-CA-Fresno', 'US'), ('Portland, OR 97201', 'US'), ('Toronto, ON', 'International'), ('London, Eng', 'International'),
                           # DE is Delaware and Germany, IN is Indiana and India.
                           ('Berlin, DE', 'Unknown'), ('Fresno, CA', 'Unknown'), ('IN', 'Unknown')]:
            self.assertEqual(geography(text, None)[0], want, text)

    def test_other_jobs_of_the_same_portal_prove_a_place(self):
        job = 'https://x.wd1.myworkdayjobs.com/en/s/job/%s/T_R1'
        rows = [('HQ', job % 'McLean-VA', True), ('Plant 4', job % 'Plant-4', False), ('Both', '', True), ('Both', '', False),
                ('Reno, NV', '', True), ('Ames, IA', '', True), ('Troy, MI', '', True), ('Pune +2 more', '', True)]
        known, coded = learn(rows)
        self.assertTrue(coded)
        for location, detail, want in [('HQ', '', 'US'), ('Plant 4', '', 'International'), ('Both', '', 'Unknown'), ('Pune +2 more', '', 'Unknown'),
                                       ('2 Locations', job % 'McLean-VA', 'US'), ('2 Locations', job % 'Salem-OR', 'US'), ('Building 9', job % 'ATL-AB', 'Unknown'), ('Elko, NV', '', 'US')]:
            self.assertEqual(infer(location, detail, known, coded)[0], want, location)
        # One foreign "City, XX" and the codes of this portal prove nothing.
        self.assertFalse(learn(rows + [('Berlin, DE', '', False)])[1])
        everywhere = [dict(name='*', country='US', place='every site', evidence='https://example.org')]
        self.assertEqual(infer('Main office', '', {}, False, everywhere)[0], 'US')
        self.assertEqual(infer('Toronto, Ontario, Canada', '', {}, False, everywhere)[0], 'International')
        self.assertEqual(geography('Main office', None, everywhere)[0], 'Unknown', 'an employer-wide row is the last resort only')


class Store(unittest.TestCase):
    def setUp(self):
        self.d = db(':memory:')
        self.job = dict(posting_id='1', title='Engineer', company='x', location='Dallas, Texas', explicit_us=None, requisition='1',
            description='Do', detail='https://hdpc.fa.us2.oraclecloud.com/1')

    def scan(self, time, *jobs, i=9):
        detail = 'https://' + history.urlsplit(history.cfg[i]['board']).hostname + '/'
        jobs = [dict(self.job, **j, detail=detail + j.get('posting_id', '1')) for j in jobs]
        apply_batch(self.d, dict(i=i, time=time.isoformat(), jobs=jobs, board=dict(declared_total=len(jobs), pages=1)))

    def titles(self, sql, *args):
        return [r[0] for r in self.d.execute(sql, args)]

    def test_overlapping_windows_list_a_job_once(self):
        i = next(c['i'] for c in history.cfg.values() if c['platform'] == 'Workday' and c['status'].startswith('Full') and not c['review'])
        first, second = ny(2026, 12, 12, 20), ny(2026, 12, 13, 20)
        a = dict(posting_id='1', title='A', dates=[['workday.startDate', '2026-12-12']])
        b = dict(posting_id='2', title='B', requisition='2', dates=[['workday.postedOn', 'Posted Today']])
        self.scan(first, a, i=i)
        update_shortlist(self.d, first)
        self.scan(second, a, b, i=i)
        update_shortlist(self.d, second)
        update_shortlist(self.d, second)
        # Both days' windows hold A, but the second shortlist adds only B.
        self.assertEqual([r['title'] for r in recent_rows(self.d, second)], ['B', 'A'])
        self.assertEqual(self.titles('select title from shortlist where at=?', first.isoformat()), ['A'])
        self.assertEqual(self.titles('select title from shortlist where at=?', second.isoformat()), ['B'])

    def test_a_held_employer_is_released_by_a_verified_entity_only(self):
        name, relation = next(iter(history.cfg[13]['entities'].items()))
        self.scan(ny(2026, 12, 12, 9), dict(posting_id='1'), dict(posting_id='2', entity='Other LLC'), i=13)
        self.assertEqual(self.titles('select count(*) from active_us'), [0])
        self.scan(ny(2026, 12, 13, 9), dict(posting_id='1', entity=name), dict(posting_id='2', entity='Other LLC'), i=13)
        self.assertEqual([tuple(r) for r in self.d.execute('select pid,relation from active_us')], [('1', relation)])

    def test_dates_of_an_earlier_scan_are_kept(self):
        i = 28
        self.scan(ny(2026, 12, 12, 9), dict(dates=[['workday.postedOn', 'Posted Today'], ['workday.startDate', '2026-12-12']]), i=i)
        # A later list page has only the label, and no description was read.
        self.scan(ny(2026, 12, 13, 9), dict(description=None, dates=[['workday.postedOn', 'Posted Yesterday']]), i=i)
        r = self.d.execute('select * from jobs').fetchone()
        self.assertEqual((r['posted_day'], r['date_class'], r['description']), ('2026-12-12', 2, 'Do'))
        # The portal moved the date: the new one counts, as a republication.
        self.scan(ny(2026, 12, 20, 9), dict(description=None, dates=[['workday.postedOn', 'Posted Today']], title='Engineer'), i=i)
        r = self.d.execute('select * from jobs').fetchone()
        self.assertFalse(recent(r, ny(2026, 12, 12, 10)))
        self.assertNotIn('2026-12-12', r['dates'])

    def test_our_own_us_conclusion_is_not_a_portal_statement(self):
        for day, text in ((10, 'Do'), (11, None), (12, None)):
            self.scan(ny(2026, 12, day, 9), dict(posting_id='1', description=text),
                dict(posting_id='2', description=text, requisition='2', location=None if text is None else 'HQ', explicit_us=text and True))
        rows = [tuple(r) for r in self.d.execute('select us,geo_evidence,event from jobs order by pid')]
        self.assertEqual(rows, [(1, 'location text', 'existing'), (1, 'portal country field', 'existing')])

    def test_a_stored_unknown_place_is_solved_by_a_later_job(self):
        place = lambda: self.d.execute("select geo,geo_evidence,us from jobs where pid='1'").fetchone()
        self.scan(ny(2026, 12, 12, 9), dict(posting_id='1', location='North yard'))
        self.assertEqual(place()[0], 'Unknown')
        self.scan(ny(2026, 12, 13, 9), dict(posting_id='1', location='North yard'), dict(posting_id='2', location='North yard', explicit_us=True))
        self.assertEqual((place()[0], place()[2]), ('US', 1))
        self.assertIn('other jobs of this portal', place()[1])

    def test_an_empty_board_needs_a_stated_total_of_zero(self):
        self.scan(ny(2026, 12, 12, 9))
        self.assertEqual(self.titles('select declared_total from board_scans'), [0])
        with self.assertRaises(ValueError):
            apply_batch(self.d, dict(i=9, time=NOW.isoformat(), jobs=[], board=dict(declared_total=None, pages=1)))

    def test_a_partial_list_never_removes_a_job(self):
        job = lambda n: dict(self.job, posting_id=str(n), requisition=None, detail='https://temple.taleo.net/%d' % n)
        push = lambda day, ids, i=60, **board: apply_batch(self.d, dict(i=i, time=ny(2026, 12, day, 9).isoformat(),
            jobs=[job(n) for n in ids], board=dict(declared_total=102, pages=1, partial=True, **board)))
        push(10, range(20))
        push(12, [0, 20])
        push(14, [0])
        self.assertEqual(self.titles("select count(*) from jobs where status='listed'"), [21])
        self.assertEqual(self.titles("select event from jobs where pid='20'"), ['new'])
        self.assertEqual(set(self.titles('select scope from runs')), {'partial'})
        self.assertEqual(set(self.titles('select status from board_scans')), {'partial_list'})
        with self.assertRaises(ValueError):
            push(15, [0], i=70)

    def test_a_sitemap_keeps_other_units_as_links_and_old_jobs_complete(self):
        # Employer 1 is restricted today. The test switches its sitemap reader on.
        self.enterContext(mock.patch.dict(history.cfg[1], status=history.STATUS[1]))
        url = 'https://jobs.ou.edu/jobs/'
        stub = dict.fromkeys(('company', 'description', 'location', 'explicit_us', 'requisition', 'department', 'apply'))
        stub.update(posting_id='', id_source='url', title='', detail=url + 'a', dates=[])
        page = dict(stub, title='Coordinator', description='<p>Duties</p>', location='Oklahoma City, Oklahoma, US', explicit_us=True,
            requisition='493832', department='College of Medicine', dates=[['pageup.datePosted', '2026-12-09T21:39:56Z']])
        def push(day, jobs, *links):
            apply_batch(self.d, dict(i=1, time=ny(2026, 12, day, 9).isoformat(), jobs=jobs,
                board=dict(declared_total=340, pages=2, partial=True, refused='HTTP 202', links=links)))
        push(10, [page], [url + 'b', 'out of scope: Operations - NRM'], [url + 'c', 'not read yet'])
        push(12, [stub], [url + 'c', 'out of scope: Human Resources'])
        # Only links, because a whole reading can meet jobs of other units alone.
        push(14, [], [url + 'd', 'not read yet'])
        rows = self.d.execute("select pid,title,description,req,department,posted_day,date_class,us,event,status,misses from jobs where i=1").fetchall()
        self.assertEqual([tuple(r) for r in rows], [('REQ-493832', 'Coordinator', 'Duties', '493832', 'College of Medicine', '2026-12-09', 2, 1, 'existing', 'listed', 0)])
        self.assertEqual([tuple(r) for r in self.d.execute('select url,event,first_seen<last_seen from candidates order by url')],
            [(url + 'b', 'out of scope: Operations - NRM', 0), (url + 'c', 'out of scope: Human Resources', 1), (url + 'd', 'not read yet', 0)])
        with self.assertRaises(ValueError):
            push(15, [dict(stub, detail=url + 'unknown')])

    def test_an_older_database_is_upgraded_in_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'old.sqlite')
            with sqlite3.connect('history.sqlite') as source, sqlite3.connect(path) as copied:
                source.backup(copied)
            source.close(), copied.close()
            for _ in range(2):
                d = db(path)
                self.assertEqual(d.execute('select count(*) from jobs').fetchone()[0], 262)
                self.assertEqual(d.execute('select count(*) from events').fetchone()[0], 503)
                self.assertEqual(list(recent_rows(d, NOW)), [], 'rows without stored evidence are not recent')
                d.close()


class Config(unittest.TestCase):
    def test_scope_and_urls_are_enforced(self):
        items = read('employers.json')
        self.assertEqual(len(validate_config(items)), 100)
        for change in [lambda x: x.pop(), lambda x: x[5].update(i=200), lambda x: x[80].update(feed='https://evil.invalid/x'),
                       lambda x: x[13].update(board='http://globalp.wd5.myworkdayjobs.com/x'), lambda x: x[13].update(seconds=1),
                       lambda x: x[13].update(status='Probably fine'), lambda x: x[13].update(board='', sample='')]:
            bad = copy.deepcopy(items)
            change(bad)
            with self.assertRaises(ValueError):
                validate_config(bad)


if __name__ == '__main__':
    unittest.main()
