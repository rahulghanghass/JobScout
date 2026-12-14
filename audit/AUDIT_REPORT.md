# JobScout audit report

*Record of the audit phase, tag `audit-complete-20261213`. For the current state see STATUS.md, PLATFORM_COVERAGE.md and BUG_REGISTER.md.*

Date: 13 December 2026. Scope: the 23 configured employers of the 100-employer pilot.

**Result: ready for a limited supervised pilot.** The collector now reads whole boards instead of samples, and the defects that could stop it or hide jobs are corrected. It is not ready to run unattended, because it has been observed on only one calendar day.

## Findings

| Severity | Found | Corrected |
|---|---:|---:|
| Critical | 2 | 2 |
| High | 7 | 7 |
| Medium | 9 | 8 |
| Low | 5 | 4 |
| Total | 23 | 21 |

Details are in BUG_REGISTER.md. The two open items are JS-19 (warehouse jobs without a stated country) and JS-20 (dependency advisories that are not exploitable here).

## What changed for the user

| | Before | After |
|---|---|---|
| Employers with a whole board read | 2 | 10 |
| Jobs stored from whole boards | 241 | 4,044 |
| US jobs in the US sheet | 117 | 438 |
| Oracle employer 68 | 50 links | 1,039 of 1,039 jobs |
| Workday employer 18 | 40 of 95 links | 95 of 95 jobs with descriptions |
| Report when a portal refuses | none | written, with a Failures sheet |

Of the 4,044 jobs, 3,478 belong to four boards (13, 30, 68 and 89) that are still under review. Their link to the pilot employer or their US location is not settled. These jobs are tracked by title and stay out of the US sheet.

## Evidence

- 26 Rust and 29 Python tests pass. Thirteen of the Python tests fail on the original code.
- Two live collections ran on 13 December 2026. In the second, all eight Workday, Oracle and iCIMS boards matched an independent total.
- The second run was killed after 50 seconds and resumed. There were no duplicate events and no false changes, and the database was intact.
- Four stored jobs were compared with their rendered pages. Titles and requisition numbers matched, and so did 191 of 192 description lines. The one difference was a heading joined to its text, which was then corrected.
- The packaged ZIP was installed, built, tested and run live from a folder with spaces in its name.

## Strict 24-hour result

No job qualified. The latest verified US publication was 12 December 2026, 00:47 UTC (11 December, 7:47 p.m. in New York). Only Greenhouse supplies a field for first publication. The rule was not relaxed.
