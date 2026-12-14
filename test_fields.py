import json, unittest
import fields, history
from fields import extract

TEXT = """About the role
We ship freight.
Responsibilities:
Plan routes
Use Excel and SQL daily.
Required Qualifications
Bachelor's degree in logistics
3+ years of experience in the logistics industry
Preferred Qualifications
Python
What we offer
401(k) and 5 years of vesting
Applicants must be authorized to work in the United States. We are unable to sponsor visas for this role.
We do not discriminate on the basis of citizenship or national origin.
Must be a U.S. citizen; Active Secret clearance is required."""


class Fields(unittest.TestCase):
    def test_values_are_verbatim_and_sorted_into_sections(self):
        f = extract(TEXT)
        self.assertEqual(f['responsibilities'], ['Plan routes', 'Use Excel and SQL daily.'])
        self.assertEqual(f['mandatory_qualifications'], ["Bachelor's degree in logistics", '3+ years of experience in the logistics industry'])
        self.assertEqual(f['preferred_qualifications'], ['Python'])
        self.assertEqual(f['education'], ["Bachelor's degree in logistics"])
        self.assertEqual(f['experience'], f['industry_experience'])
        self.assertEqual(f['technical_skills'], ['Excel', 'SQL', 'Python'])
        self.assertEqual(f['work_authorization'], ['Applicants must be authorized to work in the United States.'])
        self.assertEqual(f['sponsorship'], ['We are unable to sponsor visas for this role.'])
        self.assertEqual(f['citizenship'], ['Must be a U.S. citizen;'])
        self.assertEqual(f['clearance'], ['Active Secret clearance is required.'])
        for k, values in f.items():
            self.assertTrue(all(v in TEXT for v in values), k)

    def test_nothing_is_invented(self):
        self.assertEqual(extract('Join us. Great team.'), {})
        self.assertEqual(extract(None), {})
        self.assertNotIn('citizenship', extract('Equal opportunity regardless of citizenship.\nGood citizenship award'))

    def test_only_changed_descriptions_are_derived_again(self):
        d = history.db(':memory:')
        history.replay(d)
        self.assertEqual(fields.update(d), 241)
        self.assertEqual(fields.update(d), 0)
        d.execute("update jobs set digest='x' where i=63 and pid=(select min(pid) from jobs where i=63)")
        self.assertEqual(fields.update(d), 1)
        rows = [json.loads(r[0]) for r in d.execute('select fields from job_fields')]
        self.assertGreater(sum('mandatory_qualifications' in r or 'preferred_qualifications' in r for r in rows), 200)


if __name__ == '__main__':
    unittest.main()
