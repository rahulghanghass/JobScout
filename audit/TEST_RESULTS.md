# Test results

## Sitemap reader, 14 December 2026

| Check | Result |
|---|---|
| cargo fmt, cargo clippy with warnings as errors | clean |
| cargo test --locked | 53 passed, 6 of them new |
| Python unittest | 100 passed, 1 of them new |
| JobScout.cmd build, parity with recovery, demo, integrity | passed |

The samples from jobs.ou.edu (robots.txt, sitemap, two job pages), the robots.txt of Boise State and the MaineHealth challenge page are captured. The job numbers in the gap test are made up, because no MaineHealth sitemap could be read.

One live trial, `test01`, employers 1 and 16 in `runs/test`, 14:24:15 to 14:24:26 New York time, exit code 1:

| ID | Jobs | Dates | Result |
|---:|---:|---:|---|
| 1 | 0 | 0 | robots.txt and the sitemap were read. The first job page answered HTTP 202, and reading stopped. |
| 16 | 0 | 0 | Restricted, so not contacted. Its robots.txt had answered HTTP 403 at 14:16. |

Employer 1 was marked "Partial retrieval supported" for the trial and is restricted again since. Before the trial, six of its job pages were read by hand, and a seventh request was refused with HTTP 202. That may have contributed to the refusal. The reader has therefore not yet stored a live job.

## Correction JS-43, 14 December 2026

Offline only. No portal was contacted.

| Check | Result |
|---|---|
| cargo fmt, cargo clippy with warnings as errors | clean |
| cargo test --locked | 47 passed, 2 of them new |
| Python unittest | 99 passed, 1 of them new |
| JobScout.cmd demo, parity with recovery, integrity | passed |
| New Rust tests with the old refusal put back | 4 of 47 fail, as intended |

The page 90 test rebuilds the Capital One failure from the log. The log gives the repeated posting and the page. The other numbers and the total in the test are made up.

## Validation, 14 December 2026

All times are New York time. No code, configuration or setting was changed in any copy. The runs did not overlap.

| | val-day02, audited version (cf91ccf) | cal-day01, calendar version (8160992) |
|---|---|---|
| Start and end | 05:44:00 to 05:48:40 | 05:50:48 to 08:19:36 |
| Duration | 4 min 40 s | 2 h 28 min 48 s |
| Exit code | 0 | 1, because one employer failed |
| Boards read | 10 of 10 | 54 of 55: 48 whole boards, 6 partial lists |
| Failures | none | Capital One (79): posting R1001715 repeated on page 90, so the scan was refused as partial. Nothing was stored for it |
| Jobs stored | 4,037: 4,027 listed, 10 missing once | 21,426 |
| US jobs in the US sheet | 438 | 14,853, and 3,794 more held for review |
| New, changed, removed | 8, 1, 0 | none possible, the first run is the baseline |
| Strict 24h rows | 0 | does not apply |
| Recent Postings rows | does not apply | 25: 23 of class 2, 2 of class 3 |
| Shortlist rows | does not apply | 0 |
| Qualified outside window rows | does not apply | 2 |

The calendar run used `SCOUT_MAX_DETAILS=50`. One more page, a job of employer 46, answered HTTP 202 and was stored without a description.

Qualified outside window:

| Company | Title | Matching level |
|---|---|---|
| Choctaw Nation of Oklahoma | Performance Analyst - Reporting and Analytics | Exceptional (100) |
| Unifi Aviation, LLC | People Analytics & Insights Analyst | Very strong (92) |

### Criteria

| Criterion | Audited, val-day02 | Calendar, cal-day01 |
|---|---|---|
| Command succeeded, or Failures explains every failed employer | Pass. Exit 0 | Pass. Exit 1, and the Failures sheet names employer 79 and the reason |
| Counts match the portal for five employers | Pass. 63: 14 and 14. 30: 56 and 56. 89: 544 and 544. 68: 1,029 and 1,029. 80: 227 stored, 228 live, one job was published at 05:47:29, after its scan | Pass. 63: 14 and 14. 10: 1,253 and 1,253. 88: 122 and 122. 80: 228 stored, 226 live, the two missing jobs now answer 404. 68: 1,028 stored, 1,029 and then 1,031 live, four jobs dated 14 December are not in the scan |
| One new, one changed and one removed job match the portal | New: pass, 68/2443009, 68/2443660 and 89/R-31066. Changed: pass, 68/2436158 has the new title. Removed: not observable, no job is marked removed | Not observable. First run |
| No job shown as removed while still open | Not observable. No job is marked removed. The 10 missing jobs are also absent from the complete boards read by cal-day01 | Not observable. First run |
| Every Strict 24h row has a Greenhouse time inside the 24 hours | Not observable. The sheet is empty. The latest US Greenhouse publication was 11 December, 19:47 | Does not apply |
| Every Recent Postings row has class 1, 2 or 3 inside the window | Does not apply | Pass. All 25 rows checked in the database. Five checked on the portal: 10/196001, 88/33797, 77/11211, 64/12824 and 81/P177447, all with the stored date. None of the five is class 3 |
| No job appears twice | Pass. No repeated ID | Pass. No repeated ID and no repeated address |
| No job without an official number changed its JobScout ID | Does not apply | Not observable within this database, which has one run. Comparison with the development database of the same day: 15,824 such jobs are in both with the same ID, and no address has two IDs |
| Both daily files have the seven columns and list each job once | Does not apply | Pass. Shortlist has no job, only the message row. The other file has 2 different jobs |
| No job newly discovered or delivered on two days | Does not apply | Not observable. First run |
| Mandatory requirements compared by hand | Does not apply | Done for both jobs, no stated minimum is clearly missed. The Choctaw Nation posting asks for advanced Excel and an in-person Excel test |

### Limits

- val-day01 and val-day02 ran on the same date, about five and a half hours apart. They are two runs, not two days. A removal needs a second miss at least a day after the first.
- Workday answered HTTP 429 to five of the hand checks: 30/DT-20194 and 30/DT-20646-2 after val-day02, two for employer 75 and one for employer 69 after cal-day01. They were not repeated. No Workday count and no class 3 row of the calendar run was checked by hand.
- The hand checks used the public data interfaces of the portals and three job pages, not a browser.
- The six partial lists (60, 64, 70, 81, 82, 86) show fewer jobs than the portal states. Their counts were not checked.
- The Unifi job has no usable date and only "United States" as its location in the file, although its description says Atlanta, Georgia, and 22 October 2026.
- Employer 79 was not tried again.

## Matching phase, 14 December 2026

| Check | Result |
|---|---|
| cargo fmt, cargo clippy with warnings as errors | clean |
| cargo test --locked | 45 passed |
| Python unittest | 98 passed, 31 of them new |
| JobScout.cmd demo | passed: 262 jobs, 129 US, 90 groups, 25 runs, 503 events |
| JobScout.cmd parity | passed, recovery included |
| Frozen copy JobScout-calendar, commit 8160992: install, integrity, build with 45 Rust tests and parity, demo with 98 Python tests | all passed, nothing collected |

| Live run, folder `match` | Result |
|---|---|
| m01, 13 boards, most of them shared | 13 of 13 |
| m02, all 55 boards | 54 of 55. Paused after 27 boards to lower the number of descriptions from 200 to 50, then resumed under the same ID. AdventHealth gave 3,994 of 3,995 jobs and was rejected. |
| m02 repeated | AdventHealth read completely, 3,992 jobs. 55 of 55 in about 3 hours 10 minutes altogether. |
| m03, 11 boards again | 11 of 11 in 4 minutes. 23,727 jobs before and after, none lost, none twice. |
| m04, employers 69 and 88, 15 descriptions each | 2 of 2. The filter set aside 1,473 of 1,795 and 75 of 122 listed jobs. None of the 26 new descriptions belongs to an unrelated title. |
| Kansas State University (46) | The job pages answered with a challenge after three descriptions. Reading stopped, the list was kept. |

Regression tests by task:

| Task | Tests |
|---|---|
| Locations | test_codes_that_prove_a_country_and_codes_that_do_not, test_other_jobs_of_the_same_portal_prove_a_place, test_a_stored_unknown_place_is_solved_by_a_later_job |
| Description priority | The Workday order test in `src/boards.rs` (recent and relevant first, jobs abroad not read) |
| Hiring companies | test_hiring_entity, test_history_is_never_lent_to_another_company |
| Custom identifiers | test_a_job_without_a_number_keeps_its_id_and_is_delivered_once |
| Mandatory screening | twelve tests in class Mandatory of test_match.py |
| Years of experience | test_years_count_all_work_when_the_wording_is_open, with lines of two stored postings, and test_rejections (Registered Nurse) |
| Relevance filter | only_clearly_unrelated_titles_are_set_aside (Rust) and test_unrelated_titles_are_stored_but_not_matched, both on title_cases.json |
| Second list | test_jobs_outside_the_window_have_their_own_file_and_record, test_the_note_on_the_title_states_the_date |
| Two scans on one day, one on the next | test_a_second_scan_on_the_same_day_loses_no_delivered_job |
| Scoring | five tests in class Evidence of test_match.py |
| H-1B history | test_extract_equals_the_research_workbook |
| Found, recommended, delivered | test_only_the_finished_file_marks_a_job_as_recommended |
| One run at a time | test_a_second_run_is_refused_until_the_first_ends |

Checked by hand: all qualified jobs, the jobs with 76 points or more, every sentence about citizenship or clearance that did not reject a job in 1,618 descriptions, and 26 rejections with a single reason. One of those 26 is debatable: a degree "with emphasis in finance".

The corrections JS-40 to JS-42 were run on a copy of the database of 14 December, without a new collection: both delivered jobs are in the renamed file with the right note, and a file locked by another program stops the run with a message.

Not tested live: a dated Shortlist with real jobs, and a second day.

## Development phase, 13 and 14 December 2026

| Check | Result |
|---|---|
| cargo fmt, cargo clippy with warnings as errors | clean |
| cargo test --locked | 42 passed |
| Python unittest | 67 passed |
| JobScout.cmd demo | passed: 262 jobs, 129 US, 90 groups, 25 runs, 503 events |
| JobScout.cmd parity | passed: no difference from the Python reference, recovery included |
| OSV scan of 272 packages | 2 unmaintained packages, no vulnerability |
| Older live database opened by the new version | 509 stored jobs of three boards recognised, none new |
| ZIP extracted to a folder with spaces: install, integrity, build, live run of 3 employers | all passed, build in 3 minutes. Only files in `audit` changed afterwards. |

### Live runs

| Run | Result |
|---|---|
| pilot01, all 60 supported employers, 20 descriptions each | 60 of 60, 23,696 jobs |
| pilot01 repeated with the same ID | 13 seconds, nothing added |
| pilot02, 17 employers | 16 of 17. Honda showed 302 of 303 jobs and was rejected. 9 new, 2 missing, 21 false "modified" (JS-32). |
| pilot03, 4 employers after the corrections | 4 of 4, Honda 303 of 303 |
| pilot04, Chicago Public Schools | 841 jobs, all unchanged |
| val-day01, audited version | 10 of 10, 4,029 jobs |

Two defects were found only by these live runs: JS-31 and JS-32. After JS-32 was corrected, the wrong evidence text of employer 81 was repaired in the trial database, which caused 39 one-time changes in pilot03.

Simulated only: removed jobs, reposts, mass loss, jobs that receive an official number later, jobs without a page of their own, and clock changes.

## Audit phase

Windows 11, Python 3.12.5, rustc 1.100.1 (x86_64-pc-windows-gnu), 13 December 2026. All commands below were run during this audit.

## Before any correction (commit 3264443)

| Command | Exit | Result |
|---|---:|---|
| cargo check --all-targets --locked | 0 | no warnings |
| cargo fmt --all -- --check | 0 | clean |
| cargo test --all-targets --locked | 0 | 19 passed, 0 failed |
| cargo clippy --all-targets --locked -- -D warnings | 0 | no warnings |
| cargo build --release --locked | 0 | built |
| JobScout.cmd integrity, demo, parity | 0 | 16 Python tests passed |

The original suite passed while two critical defects were present.

## After correction

| Command | Exit | Result |
|---|---:|---|
| cargo check --all-targets --locked | 0 | no warnings |
| cargo fmt --all -- --check | 0 | clean |
| cargo clippy --all-targets --locked -- -D warnings | 0 | no warnings |
| cargo test --all-targets --locked | 0 | 26 passed, 0 failed |
| cargo build --release --locked | 0 | built |
| JobScout.cmd demo | 0 | 29 Python tests and the legacy script passed, baseline counts unchanged |
| JobScout.cmd build (tests, release build, parity, recovery) | 0 | 241 shared jobs, 0 differences in 10 fields |
| New Python tests against the original code | 1 | 13 of 29 fail, as intended |

## Clean installation

The ZIP was extracted into a folder named `clean audit with spaces`. Install.cmd, integrity, build and a live feed collection all exited 0, and integrity passed again afterwards. One Python test was added after this check.

Python, Rust and the C compiler were already on the computer. Installing those, installing Chromium, and building with the Microsoft C++ toolchain were not tested.

## Live runs

| Run | Exit | Result |
|---|---:|---|
| audit01: feeds, boards and browser probes | 1 | 20 of 23 employers read. Employers 25, 66 and 85 refused. About 11 minutes. |
| audit02: feeds and boards, killed after 50 seconds | 137 | 3 employers stored, database intact |
| audit02 resumed | 0 | 10 of 10 employers read, about 10 minutes |

Exit 1 for audit01 is the intended signal that some employers failed.

## Simulated, not observed live

New, modified, missing and removed jobs, reposts, mass loss, HTTP 429 and 503 handling, TLS failure, oversized responses, daylight saving changes and hung processes were tested with fixtures. No job changed between the two live runs.

## Not tested

Collection across several days, boards near the Workday limit, more than 23 employers, and other Windows versions.
