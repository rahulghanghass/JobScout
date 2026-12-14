"""Resume reading, mandatory checks, scoring, sponsorship evidence and the delivered mark. The resume is invented."""
import json, re, sqlite3, tempfile, unittest, zipfile
from datetime import date
from pathlib import Path
from xml.etree.ElementTree import fromstring
import history, jobscout, match
from history import apply_batch, cfg, clock, db
from match import Resume, authorization, dated, deliver, evaluate, level, readable, relevant, run, same_company, screen, shortlist, sponsorship, wanted
from fields import extract

RESUME = """# Sample Person
## SKILLS
**Tools:** Power BI (DAX, Power Query), SQL, Excel, Tableau, Alteryx (coursework), Visio
## PROFESSIONAL EXPERIENCE
### Data Analyst | City of Sample (Department of Permits) | Jul 2024 – Present
- Built Power BI dashboards and monthly reports on KPIs with SQL Server data.
- Gathered business requirements from managers and wrote test cases for UAT.
- Reconciled payments and prepared the budget forecast.
- Validated data quality against source systems and automated ETL loads in Python.
### Reporting Analyst | Sample Freight (Logistics) | Jan 2023 – Dec 2023
- Wrote SQL queries and Excel reports on delivery trends.
## PROJECTS
### Loan Dashboard | Snowflake, Power BI | Personal project
- Loaded public mortgage loans into Snowflake.
### Sales Model | scikit-learn | Coursework
- Trained a machine learning model.
## EDUCATION
### Master of Science, Business Analytics | Sample University | May 2024
**Relevant Coursework:** Data Visualization (Tableau)
## CERTIFICATIONS
Microsoft Certified: Fabric Analytics Engineer Associate
"""
JOB = """Responsibilities
Build Power BI dashboards and reports for city managers.
Gather business requirements from departments.
Validate data quality and reconcile payment data.
Prepare the budget forecast each quarter.
Qualifications
Bachelor's degree in Business, Analytics or a related field
2+ years of experience with SQL and Power BI
Experience with Excel and SQL Server
Preferred Qualifications
Experience with Python
"""
ME = Resume(RESUME, date(2026, 12, 14))


def job(text=JOB, title='Data Analyst', i=70, **more):
    return dict(dict(i=i, title=title, description=text, entity=None, relation='', company='X'), **more)


class Evidence(unittest.TestCase):
    def test_work_projects_and_courses_stay_apart(self):
        self.assertEqual(ME.months, 29 + 11)
        level = {k: ME.skills[k][1] for k in ('Power BI', 'Snowflake', 'Tableau', 'Alteryx', 'Visio', 'machine learning', 'Microsoft Fabric', 'AWS')}
        self.assertEqual(level, {'Power BI': 'professional', 'Snowflake': 'personal project', 'Tableau': 'coursework', 'Alteryx': 'coursework',
            'Visio': 'listed', 'machine learning': 'coursework', 'Microsoft Fabric': 'certificate', 'AWS': ''})
        self.assertEqual((ME.skills['SQL'][3], ME.skills['Power BI'][3], ME.skills['Snowflake'][3]), (40, 29, 0))
        self.assertEqual((ME.industries['transportation and logistics'][1], ME.industries['finance and insurance'][1]), ('professional', 'personal project'))
        with self.assertRaises(ValueError):
            Resume('## SKILLS\nSQL', date(2026, 12, 14))

    def test_a_fitting_job_is_qualified_and_quotes_its_evidence(self):
        x = evaluate(ME, job())
        self.assertEqual((x['outcome'], x['problems']), ('qualified', []))
        self.assertGreaterEqual(x['score'], 80)
        quote = re.search(r'Resume: "(.+?)…?"', x['reasons'][-1])[1]
        self.assertIn(quote, RESUME)
        self.assertEqual(evaluate(ME, job()), x)

    def test_coursework_earns_less_than_work(self):
        course = evaluate(ME, job(JOB.replace('Excel and SQL Server', 'Tableau')))
        self.assertLess(course['score'], evaluate(ME, job())['score'])
        self.assertIn('Tableau (coursework)', '\n'.join(course['reasons']))

    def test_unrelated_work_scores_low(self):
        text = 'Responsibilities\nDrive forklifts in the cold store.\nLoad pallets onto waiting trucks.\nClean the machines after every shift.\nRepair broken pallets by hand.\n'
        self.assertNotEqual(evaluate(ME, job(text))['outcome'], 'qualified')
        self.assertLess(evaluate(ME, job(text))['score'], 40)
        # Office phrases alone are no match either.
        text = 'Responsibilities\nDocument procedures for the office.\nWork with stakeholders across departments.\nEnsure compliance of all forms.\n'
        self.assertEqual(evaluate(ME, job(text))['outcome'], 'below minimum')
        # A high score from too little evidence is no recommendation.
        text = 'Responsibilities\nBuild dashboards for managers.\nPublish dashboards every week.\nMaintain all dashboards and reports.\nQualifications\nExcellent communication skills\n'
        x = evaluate(ME, job(text))
        self.assertGreaterEqual(x['score'], 80)
        self.assertEqual((x['outcome'], x['problems'][0][:16]), ('review', 'fewer than three'))

    def test_no_duties_no_score(self):
        x = evaluate(ME, job('Join our great team. Apply today.'))
        self.assertEqual((x['outcome'], x['score']), ('review', None))


class Mandatory(unittest.TestCase):
    def outcome(self, line, **more):
        return evaluate(ME, job(JOB.replace('Experience with Excel and SQL Server', line), **more))

    def test_rejections(self):
        for line, why in [
            ('5+ years of experience in analytics', 'needs 5 years'),
            ('Minimum of seven (7) years of experience', 'needs 7 years'),
            ('2 years of experience with AWS', 'with a system that the resume does not show'),
            ('3 years as a Registered Nurse', 'licensed profession'),
            ('Two years of nursing experience required', 'licensed profession'),
            ('5 years of experience, including 1 year with SQL', 'needs 5 years'),
            ('7+ years in digital marketing, with at least 3 years in sales', 'needs 7 years'),
            ('Proficiency in AWS and Databricks', 'Databricks, AWS not in the resume'),
            ("Bachelor's degree in Nursing", 'degree in another field'),
            ('Ph.D. in Economics required', 'doctoral degree'),
            ('Active CPA required', 'CPA not in the resume'),
            ('Must be a U.S. citizen', 'only citizens'),
            ('Must be a U.S. Citizen or Green Card holder.', 'only citizens'),
            ('Must be a U.S. Person', 'only citizens'),
            ('Active Secret clearance is required', 'security clearance'),
            ('Candidates must be authorized to work without sponsorship now or in the future', 'rules out sponsorship'),
        ]:
            x = self.outcome(line)
            self.assertEqual(x['outcome'], 'rejected', line)
            self.assertIn(why, ' '.join(x['problems']), line)
            self.assertIn(line[:30], ' '.join(x['problems']), 'the posting is quoted')

    def test_preferences_and_alternatives_do_not_reject(self):
        for line in ('AWS is a plus', 'Experience with Tableau, Power BI or Looker', 'Experience of 10 years is preferred',
                     "Bachelor's degree in Computer Science, Analytics or a related field", 'Strong communication skills'):
            self.assertEqual(self.outcome(line)['outcome'], 'qualified', line)
        self.assertEqual(self.outcome('Familiarity with a ticket system such as ServiceNow')['outcome'], 'review')
        x = self.outcome('With 90 years of experience, we are proud of our company')
        self.assertNotIn('years', ' '.join(x['problems']))

    def test_years_of_another_way_in_do_not_reject(self):
        for line in ('High school diploma and seven years of experience', 'If education requirements are not met, at least seven years of experience required',
                     "Bachelor's degree in Business and 2 years of experience\nBachelor's degree in Business and 6 years of experience"):
            self.assertEqual(self.outcome(line)['outcome'], 'qualified', line)
        self.assertEqual(self.outcome("Bachelor's degree in Business and 6 years of experience")['outcome'], 'rejected')

    def test_without_a_requirements_section_nothing_is_qualified(self):
        x = evaluate(ME, job(JOB.split('Qualifications')[0]))
        self.assertGreaterEqual(x['score'], 80)
        self.assertEqual((x['outcome'], x['problems'][0][:26]), ('review', 'no section with requiremen'))
        self.assertEqual(evaluate(ME, job(JOB.replace('\nQualifications', '\nYour Expertise:').replace('2+ years', '7+ years')))['outcome'], 'rejected')

    def test_a_preference_inside_a_requirement(self):
        x = self.outcome('7+ years of relevant experience, preferably in Commercial Finance')
        self.assertEqual((x['outcome'], x['problems'][0][:13]), ('rejected', 'needs 7 years'))
        self.assertEqual(self.outcome('Degree required; 9 years of experience preferred')['outcome'], 'qualified')
        self.assertEqual(self.outcome('9 years of experience preferred')['outcome'], 'qualified')

    def test_a_named_field_of_work_must_be_shown(self):
        x = self.outcome('2+ years of relevant experience in finance/accounting required')
        self.assertEqual((x['outcome'], x['problems'][0][:33]), ('review', 'needs 2 years of finance or accou'))
        # The fields before the years belong to the degree.
        self.assertEqual(self.outcome("Bachelor's degree in marketing, accounting or related field and 2 years of experience in reporting")['outcome'], 'qualified')
        # "etc." makes the tools examples.
        self.assertEqual(self.outcome('2 years of experience writing code with analytic tools (SAS, SPSS, Stata, etc.)')['outcome'], 'review')
        self.assertEqual(self.outcome('Solid understanding of IFRS standards and KPIs')['outcome'], 'review')

    def test_years_count_all_work_when_the_wording_is_open(self):
        # Lines of stored postings: Flexport 8011615 (Analyst, Transportation & Supply Chain Strategy) and AAA Life 2238 (Investment and Treasury Analyst II).
        for line in ('3–6 years of experience in supply chain analytics, transportation strategy, network design, or a closely related analytical role.',
                     '2-3 years of experience in accounting, finance, investments, or a related field.', '2 years in insurance or comparable work'):
            x = self.outcome(line)
            self.assertEqual((x['outcome'], x['problems']), ('qualified', []), line)
        self.assertEqual(self.outcome('6 years of experience in accounting or a related field')['outcome'], 'rejected', 'more than all the work shown')
        # An area that the resume shows for fewer years is a question. Being open to others leaves a nurse line open too.
        for line in ('2 years of experience in budget forecasting and reconciliation of payments, with Snowflake', '3 years as a Registered Nurse or in a related field'):
            self.assertEqual(self.outcome(line)['outcome'], 'review', line)
        self.assertEqual(self.outcome('2 years of billing experience in a skilled nursing facility')['outcome'], 'review')
        # The open wording of the degree says nothing about the years with a system.
        self.assertEqual(self.outcome("Bachelor's degree in business or related field and 2 years of experience with AWS")['outcome'], 'rejected')

    def test_knowledge_without_evidence_is_a_question(self):
        for line in ('Knowledge of Generally Accepted Accounting Principles (GAAP).', 'Working knowledge of AWS'):
            self.assertEqual(self.outcome(line)['outcome'], 'review', line)

    def test_every_open_point_is_named(self):
        for line in ('Strong communication skills', 'No prior full-time experience in HR is required', "Bachelor's degree in marketing, business or a related field"):
            self.assertEqual(self.outcome(line)['notes'], [], line)
        for line in ('Ability to lift 50 pounds', 'Must be able to travel and work in a team', 'Must hold a notary commission'):
            self.assertIn(line, ' '.join(self.outcome(line)['notes']))
        many = '\n'.join(f'Must hold a local permit of type {c}' for c in 'ABCDEFGHIJ')
        self.assertEqual(len(self.outcome(many)['notes']), 10)

    def test_a_preference_in_the_middle_ends_no_section(self):
        f = extract('Qualifications\nAdvanced Excel\nExperience with BI tools or SAP a plus\nStrong financial modeling skills\nPreferred: Python\nKnowledge of audits\nPreferred Qualifications\nA third language')
        self.assertEqual(len(f['mandatory_qualifications']), 5)
        self.assertEqual(f['preferred_qualifications'], ['A third language'])

    def test_real_sponsorship_sentences(self):
        for s in ('This position is not open for Visa sponsorship or to existing Visa holders',
                  'At this time, Ally will not sponsor a new applicant for employment authorization for this position.',
                  'Please do not apply if you currently require or may require employer-sponsored immigration support now or in the future.',
                  'AAA Life Insurance Company does not offer immigration sponsorship for this position.',
                  '**No Sponsorship offered for this position**', 'Employment Sponsorship Offered: No', 'This role does not currently offer employment visa sponsorship.',
                  'Qualified Applicants will not require employer sponsored work authorization now or in the future for employment in the United States.',
                  'Please note that you must be eligible to work without sponsorship to qualify for this position.'):
            self.assertEqual(authorization(s)[0], 'the posting rules out sponsorship', s)
        for s in ('Capital One will consider sponsoring a new qualified applicant for employment authorization for this position.', 'This position is eligible for sponsorship.'):
            self.assertEqual(authorization(s), ('', s))
        for s in ('Present findings and recommendations to project sponsors and leadership.', 'Analyzes charge transactions to properly bill Research sponsors',
                  'We do not discriminate on the basis of citizenship.', 'Facilitate smooth customs clearance.', 'Serves the citizens of Shelby County.',
                  'Act as the executive sponsor for high-value accounts'):
            self.assertEqual(authorization(s), ('', ''), s)

    def test_a_text_without_line_breaks_is_split_at_its_headings(self):
        flat = 'Overview We make helmets for people at work. ' * 15 + 'Responsibilities Build dashboards. Write SQL. Qualifications Experience 3 years of reporting experience. Preferred Qualifications Python'
        f = extract(readable(flat))
        self.assertIn('Build dashboards.', f['responsibilities'])
        self.assertEqual(f['preferred_qualifications'], ['Python'])
        self.assertEqual(re.sub(r'\s+', '', readable(flat)), re.sub(r'\s+', '', flat))


class Sponsors(unittest.TestCase):
    def test_extract_equals_the_research_workbook(self):
        z = zipfile.ZipFile('research/H1B_ATS_Pilot_100.xlsx')
        tag = lambda e: e.tag.rsplit('}', 1)[-1]
        shared = [''.join(t.text or '' for t in s.iter() if tag(t) == 't') for s in fromstring(z.read('xl/sharedStrings.xml'))] if 'xl/sharedStrings.xml' in z.namelist() else []
        names = [s.get('name') for s in fromstring(z.read('xl/workbook.xml')).iter() if tag(s) == 'sheet']
        rows = []
        for r in fromstring(z.read(f"xl/worksheets/sheet{names.index('Pilot 100') + 1}.xml")).iter():
            if tag(r) == 'row':
                row = {}
                for c in r:
                    v = ''.join(x.text or '' for x in c.iter() if tag(x) in ('v', 't'))
                    row[re.match('[A-Z]+', c.get('r'))[0]] = shared[int(v)] if c.get('t') == 's' else v
                rows.append(row)
        got = [(x['legal'], x['naics'], str(x['certified']), x['occupations']) for x in match.SPONSORS.values()]
        self.assertEqual(got, [(r['B'], r['I'], r['X'], r['Y']) for r in rows[1:]])

    def test_history_is_never_lent_to_another_company(self):
        own = sponsorship(job(i=13, entity='Global GP LLC', relation='Original H-1B employer'))
        self.assertNotIn('Ask who', own)
        self.assertIn('do not promise', own)
        other = sponsorship(job(i=7, entity='American Honda Motor Co., Inc.', relation=cfg[7]['entities']['American Honda Motor Co., Inc.']))
        self.assertIn('names American Honda Motor Co., Inc.', other)
        self.assertIn('The record belongs to', other)
        self.assertIn('not matched to that record', sponsorship(job(i=70, entity='Another School')))
        self.assertTrue(same_company('469g Siemens Healthcare Diagnostics Inc.', 'Siemens Healthcare Diagnostics, Inc.'))
        self.assertFalse(same_company('American Honda Finance Corp.', 'American Honda Motor Co., Inc.'))


class Delivery(unittest.TestCase):
    def setUp(self):
        self.d = db(':memory:')
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.addCleanup(self.d.close)

    def scan(self, time, *jobs):
        rows = [dict(posting_id=p, title=t, detail=f'https://aa142.taleo.net/careersection/ext/jobdetail.ftl?job={p}', location='Dallas, Texas', explicit_us=True,
                     company=None, requisition=p, description=x, dates=[['taleo.PostingDate', day]]) for p, t, x, day in jobs]
        apply_batch(self.d, dict(i=70, time=time, jobs=rows, board=dict(declared_total=len(rows), pages=1)))
        run(self.d, ME)
        return clock(time)

    def test_only_the_finished_file_marks_a_job_as_recommended(self):
        jobs = [('1', 'Data Analyst', JOB, 'Dec 14, 2026'), ('2', 'Data Analyst', JOB, 'Dec 1, 2026'), ('3', 'Cook', 'Cook meals.', 'Dec 14, 2026')]
        end = self.scan('2026-12-14T15:00:00+00:00', *jobs)
        history.update_shortlist(self.d, end)
        count = lambda: self.d.execute('select count(*) from recommended').fetchone()[0]
        self.assertEqual((self.d.execute('select count(*) from shortlist').fetchone()[0], count()), (2, 0), 'found is not recommended')
        path = Path(self.folder.name) / 'a.xlsx'
        with self.assertRaises(Exception):
            deliver(self.d, Path(self.folder.name) / 'missing' / 'a.xlsx', end)
        self.assertEqual(count(), 0, 'a file that was not written delivers nothing')
        self.assertEqual([r['pid'] for _, r, _ in deliver(self.d, path, end)], ['1'])
        self.assertEqual(count(), 1)
        self.assertEqual([r['pid'] for _, r, _ in deliver(self.d, path, end)], ['1'], 'the same day gives the same file')
        with zipfile.ZipFile(path) as z:
            self.assertEqual(len([n for n in z.namelist() if 'worksheets/sheet' in n and n.endswith('.xml')]), 1)
            text = z.read('xl/sharedStrings.xml').decode()
            cells = re.findall(r'<t[^>]*>([^<]*)</t>', text)
            self.assertEqual(cells[:7], ['Company or Organization', 'Job Title', 'Job Link', 'Matching Level', 'Sponsorship', 'Location', 'Minimum Qualifications Match'])
            self.assertIn('All stated minimums met', cells)
            self.assertIn('https://aa142.taleo.net/careersection/ext/jobdetail.ftl?job=1', cells)
        later = self.scan('2026-12-15T15:00:00+00:00', *jobs, ('4', 'Report Writer', JOB, 'Dec 15, 2026'))
        self.assertEqual([r['pid'] for _, r, _ in shortlist(self.d, later)], ['4'], 'delivered once only')

    def test_jobs_outside_the_window_have_their_own_file_and_record(self):
        old, new = ('2', 'Budget Analyst', JOB, 'Dec 1, 2026'), ('1', 'Data Analyst', JOB, 'Dec 14, 2026')
        path = Path(self.folder.name) / 'b.xlsx'
        pids = lambda end: [r['pid'] for _, r, _ in deliver(self.d, path, end, False)]
        end = self.scan('2026-12-14T15:00:00+00:00', old, new)
        self.assertEqual(pids(end), ['2'])
        self.assertEqual([r['pid'] for _, r, _ in deliver(self.d, path, end)], ['1'], 'the dated list is separate')
        # A second scan on the same day writes the day's file again, with everything in it.
        end = self.scan('2026-12-14T20:00:00+00:00', old, new, ('3', 'Report Writer', JOB, 'Dec 2, 2026'))
        self.assertEqual(pids(end), ['2', '3'])
        # The next day both were delivered, and job 1, now older than the window, stood in the Shortlist.
        end = self.scan('2026-12-17T15:00:00+00:00', old, new, ('3', 'Report Writer', JOB, 'Dec 2, 2026'))
        self.assertEqual(pids(end), [])
        with zipfile.ZipFile(path) as z:
            self.assertIn('No new job', z.read('xl/sharedStrings.xml').decode())

    def test_a_second_scan_on_the_same_day_loses_no_delivered_job(self):
        def files(end):
            got = []
            for inside in (True, False):
                path = Path(self.folder.name) / f'{inside}.xlsx'
                deliver(self.d, path, end, inside)
                with zipfile.ZipFile(path) as z:
                    got.append(re.findall(r'job=(\w+)', z.read('xl/sharedStrings.xml').decode()))
            return got
        fresh, old = [(p, f'Data Analyst {p}', JOB, 'Dec 14, 2026') for p in 'ABCDE'], [(p, f'Data Analyst {p}', JOB, 'Dec 1, 2026') for p in 'VWXY']
        self.assertEqual(files(self.scan('2026-12-14T15:00:00+00:00', *fresh[:4], *old[:3])), [['A', 'B', 'C', 'D'], ['V', 'W', 'X']])
        # Since then B needs a citizen, C and W got another title, V a date in the window. E and Y are new. D and X closed.
        citizen = JOB.replace('Experience with Excel and SQL Server', 'Must be a U.S. citizen')
        again = [fresh[0], (*fresh[1][:2], citizen, fresh[1][3]), ('C', 'Registered Nurse', *fresh[2][2:]), fresh[4],
                 (*old[0][:3], 'Dec 14, 2026'), ('W', 'Registered Nurse', *old[1][2:]), old[3]]
        end = self.scan('2026-12-14T20:00:00+00:00', *again)
        self.d.execute("update jobs set status='removed' where pid in ('D','X')")
        got = files(end)
        self.assertEqual([sorted(x) for x in got], [['A', 'B', 'C', 'D', 'E'], ['V', 'W', 'X', 'Y']])
        with zipfile.ZipFile(Path(self.folder.name) / 'True.xlsx') as z:
            self.assertIn('only citizens', z.read('xl/sharedStrings.xml').decode(), 'a later refusal is shown')
        self.assertEqual(files(end), got, 'and a third time')
        # The next day nothing returns, in neither file, although both dates are still in the window.
        new = ('F', 'Report Writer', JOB, 'Dec 15, 2026')
        self.assertEqual(files(self.scan('2026-12-15T15:00:00+00:00', *fresh, *old, new)), [['F'], []])

    def test_the_note_on_the_title_states_the_date(self):
        end = clock('2026-12-14T15:00:00+00:00')
        note = lambda day, kind, inside=False: dated(dict(posted_day=day, date_class=kind), end, inside)
        self.assertEqual(note('2026-12-12', 2), 'Posted 2026-12-12, before the window')
        self.assertEqual(note('2026-12-13', 2, True), 'Posted 2026-12-13')
        # No date, contradictory dates, and a repost that claims a new one.
        self.assertEqual({note(None, 5), note(None, 7), note('2026-12-14', 4), note('2026-12-01', 4)}, {'No reliable posting date'})

    def test_levels(self):
        self.assertEqual([level(n) for n in (80, 84, 85, 89, 90, 94, 95, 100)],
                         ['Suitable (80)', 'Suitable (84)', 'Strong (85)', 'Strong (89)', 'Very strong (90)', 'Very strong (94)', 'Exceptional (95)', 'Exceptional (100)'])

    def test_unrelated_titles_are_stored_but_not_matched(self):
        cases = json.loads(Path('title_cases.json').read_text('utf-8'))
        self.assertEqual({t: relevant(t) for t in cases}, cases)
        self.scan('2026-12-14T15:00:00+00:00', ('1', 'Data Analyst', JOB, 'Dec 14, 2026'), ('3', 'Registered Nurse', JOB, 'Dec 14, 2026'))
        self.assertEqual(self.d.execute('select count(*) from jobs').fetchone()[0], 2)
        self.assertEqual([r[0] for r in self.d.execute('select pid from matches')], ['1'])
        # A result from before the filter goes away.
        self.d.execute("insert into matches select i,'3',version,outcome,score,result from matches")
        run(self.d, ME)
        self.assertEqual([r[0] for r in self.d.execute('select pid from matches')], ['1'])

    def test_a_job_without_a_number_keeps_its_id_and_is_delivered_once(self):
        odd = ('', 'Data Analyst', JOB, 'Dec 14, 2026')
        end = self.scan('2026-12-14T15:00:00+00:00', odd)
        (_, r, _), = deliver(self.d, Path(self.folder.name) / 'a.xlsx', end)
        self.assertTrue(r['pid'].startswith('JS-'))
        self.assertIsNone(r['official_id'])
        later = self.scan('2026-12-14T20:00:00+00:00', odd)
        self.assertEqual([r['pid'] for _, r, _ in shortlist(self.d, later)], [r['pid']], 'still in the file of its day')
        self.assertEqual(shortlist(self.d, self.scan('2026-12-15T15:00:00+00:00', odd)), [])
        self.assertEqual(self.d.execute('select pid from jobs').fetchall()[0][0], r['pid'])

    def test_titles(self):
        self.assertTrue(wanted('Senior Data Analyst (Remote)') and wanted('Terminal Budget Analyst'))
        self.assertFalse(wanted('Registered Nurse') or wanted('Behavior Analyst') or wanted('Catalyst Operator'))


class Lock(unittest.TestCase):
    def test_a_second_run_is_refused_until_the_first_ends(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'x.lock'
            with jobscout.alone(path, 'busy'), self.assertRaisesRegex(SystemExit, 'busy'):
                with jobscout.alone(path, 'busy'):
                    pass
            with jobscout.alone(path, 'busy'):
                pass


if __name__ == '__main__':
    unittest.main()
