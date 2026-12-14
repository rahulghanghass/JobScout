# Test results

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
