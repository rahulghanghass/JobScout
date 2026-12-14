# Bug register

Baseline: commit `3264443`. Line numbers under "Where" refer to that commit. Line numbers under "Correction" refer to the corrected code.

23 issues: 21 corrected, 2 open.

| ID | Severity | Status | Issue |
|---|---|---|---|
| JS-01 | Critical | Corrected | Board discovery stopped after two pages on Workday, Oracle and iCIMS. |
| JS-02 | Critical | Corrected | One malformed value could block every later run. |
| JS-03 | High | Corrected | Board results were lost when the one configured sample job had closed. |
| JS-04 | High | Corrected | Discovered links never became job records. |
| JS-05 | High | Corrected | One blocked employer prevented the report. |
| JS-06 | High | Corrected | Distinct jobs that share a requisition were called reposts and hidden. |
| JS-07 | High | Corrected | Strict output showed one row per requisition. |
| JS-08 | High | Corrected | Child processes had no time limit. |
| JS-09 | Medium | Corrected | Direct commands could change the bundled baseline. |
| JS-10 | Medium | Corrected | Two runs minutes apart could mark a job removed. |
| JS-11 | Medium | Corrected | A real drop above 30 percent blocked an employer for good. |
| JS-12 | Medium | Corrected | No New York times. |
| JS-13 | Medium | Corrected | Failures and held rows were invisible. |
| JS-14 | Medium | Corrected | Employment type and work arrangement were dropped. |
| JS-15 | Medium | Corrected | The scope check did not cover board URLs. |
| JS-16 | Low | Corrected | A possible repost was labelled "Verified original posting timestamp". |
| JS-17 | Low | Corrected | Long text vanished from Excel cells. |
| JS-18 | Low | Corrected | robots.txt parsing was too loose. |
| JS-19 | Medium | Open, needs a decision | Twelve Flexport warehouse jobs are outside the US view. |
| JS-20 | Low | Open, not exploitable here | Dependency advisories. |
| JS-21 | High | Corrected | iCIMS pages state no job count. |
| JS-22 | Low | Corrected | Chromium ran without its sandbox. |
| JS-23 | Medium | Corrected | A single-page probe counted as a board baseline. |

## JS-01 (Critical)

Board discovery stopped after two pages on Workday, Oracle and iCIMS.

- **Where:** browser.py:298-389
- **Evidence:** The code had no loop after page 2. The earlier run recorded 40 of 95, 50 of 187 and 50 of 1,046 jobs.
- **Root cause:** Pagination was written as a single click, not as a traversal.
- **Impact:** Most jobs on these boards were never seen.
- **Correction:** Read every page through the portal's public JSON or HTML and compare with a declared total (src/boards.rs:225).
- **Status:** Corrected
- **Regression test:** Four tests in src/boards.rs cover Workday, Oracle, iCIMS and incomplete scans. Live: 8 of 8 boards complete, twice.
- **Remaining limit:** A board that changes during the scan fails and must be read again. Workday boards with 2,000 jobs or more are refused.

## JS-02 (Critical)

One malformed value could block every later run.

- **Where:** history.py:219-222, legacy.py:15
- **Evidence:** Reproduced on the original code. An `updated` value of `0001-01-01T00:00:00+05:00` raised OverflowError and a non-text title raised sqlite3.ProgrammingError. Both exited 1 instead of 3.
- **Root cause:** Only three exception types counted as bad data. Everything else was treated as temporary and kept pending.
- **Impact:** The collector retries pending batches first and stops if one fails, so collection would never run again.
- **Correction:** Treat unusable clocks as unknown. Quarantine any data error. Keep only database failures pending (history.py:240).
- **Status:** Corrected
- **Regression test:** test_poisoned_fields_are_quarantined_not_left_pending fails on the old code and passes now.
- **Remaining limit:** None known.

## JS-03 (High)

Board results were lost when the one configured sample job had closed.

- **Where:** browser.py:485-490
- **Evidence:** run_browser returned data only after the sample page passed its title and ID check.
- **Root cause:** Discovery and the sample check shared one result.
- **Impact:** Each employer would have stopped working as soon as its sample job was filled.
- **Correction:** Board scans no longer use the sample page.
- **Status:** Corrected
- **Regression test:** Board tests need no sample. Live runs passed.
- **Remaining limit:** The 13 browser-only employers still depend on one known page.

## JS-04 (High)

Discovered links never became job records.

- **Where:** browser.py, history.py:137-151
- **Evidence:** The candidates table held only URLs and dates.
- **Root cause:** Description retrieval existed only for the sample page.
- **Impact:** No titles, descriptions, locations or change tracking for discovered jobs.
- **Correction:** Store each listed job and read its description (src/boards.rs:399).
- **Status:** Corrected
- **Regression test:** Live: 325 of 325 descriptions for employers 8, 18, 31 and 61.
- **Remaining limit:** At most 200 descriptions per employer and run. None are read for boards under review.

## JS-05 (High)

One blocked employer prevented the report.

- **Where:** jobscout.py:200-204
- **Evidence:** The launcher raised an error on any nonzero exit, before report.py ran.
- **Root cause:** The exit status did not separate "failed" from "partly failed".
- **Impact:** Some portals always refuse, so a run with --browser never produced a report.
- **Correction:** Report what was stored, then exit with an error.
- **Status:** Corrected
- **Regression test:** Live run audit01: three employers refused, the workbook was written and the command exited with an error. There is no automated test.
- **Remaining limit:** None known.

## JS-06 (High)

Distinct jobs that share a requisition were called reposts and hidden.

- **Where:** history.py:182
- **Evidence:** Ten Flexport requisitions in first.json cover several different titles, for example req 675.
- **Root cause:** Any known requisition marked a new posting as a possible repost.
- **Impact:** A genuinely new job could be missing from the US and strict sheets.
- **Correction:** Flag a repost only when the title repeats or an earlier posting of that requisition has gone (history.py:195).
- **Status:** Corrected
- **Regression test:** test_distinct_job_on_a_shared_requisition_is_new fails on the old code and passes now. It also checks that a retitled replacement is still flagged.
- **Remaining limit:** A second location with the same title is still held for review, on purpose.

## JS-07 (High)

Strict output showed one row per requisition.

- **Where:** history.py:227-230
- **Evidence:** Same multi-title requisitions as JS-06.
- **Root cause:** The duplicate key ignored the title.
- **Impact:** Other qualifying titles were dropped from strict.jsonl.
- **Correction:** Add the title to the key (history.py:250).
- **Status:** Corrected
- **Regression test:** test_strict_output_keeps_every_title_of_a_requisition fails on the old code and passes now.
- **Remaining limit:** The vacancies view still groups by requisition. The Groups sheet lists all titles.

## JS-08 (High)

Child processes had no time limit.

- **Where:** main.rs:483-487, 421-430
- **Evidence:** Code reading: the collector waited for the browser and the history writer without a timeout.
- **Root cause:** Missing timeout.
- **Impact:** One hung browser would stop an unattended run forever.
- **Correction:** Stop the browser after 300 seconds and the history writer after 120 seconds (src/main.rs:434).
- **Status:** Corrected
- **Regression test:** hung_child_process_is_stopped passes.
- **Remaining limit:** None known.

## JS-09 (Medium)

Direct commands could change the bundled baseline.

- **Where:** main.rs:608-611, reference.py:25
- **Evidence:** collect and reference.py used history.sqlite by default.
- **Root cause:** Convenient default path.
- **Impact:** Live data could be mixed into the fixed evidence file.
- **Correction:** Require SCOUT_DB everywhere and SCOUT_QUEUE in Rust (history.py:23, src/main.rs:690).
- **Status:** Corrected
- **Regression test:** test_baseline_database_needs_an_explicit_path passes. The integrity check passes after a live run.
- **Remaining limit:** None known.

## JS-10 (Medium)

Two runs minutes apart could mark a job removed.

- **Where:** history.py:199
- **Evidence:** The rule counted runs and ignored time.
- **Root cause:** Removal assumed one run per day.
- **Impact:** A short outage during repeated runs could cause false removals.
- **Correction:** Also require 24 hours since the job was last seen (history.py:219).
- **Status:** Corrected
- **Regression test:** test_removal_needs_two_misses_and_a_day passes.
- **Remaining limit:** None known.

## JS-11 (Medium)

A real drop above 30 percent blocked an employer for good.

- **Where:** history.py:194
- **Evidence:** Employer 61 listed 40 jobs in the earlier browser run and lists 22 now. One of the missing jobs was checked and returns HTTP 410.
- **Root cause:** The guard had no way to accept a checked loss.
- **Impact:** Seasonal closures would stop tracking until someone edited code.
- **Correction:** SCOUT_ACCEPT_LOSS=<employer ID> accepts the drop for one run (history.py:212).
- **Status:** Corrected
- **Regression test:** test_operator_can_accept_a_real_mass_loss passes.
- **Remaining limit:** A person must check the portal first.

## JS-12 (Medium)

No New York times.

- **Where:** report.py
- **Evidence:** zoneinfo.ZoneInfo("America/New_York") raises ZoneInfoNotFoundError on this Windows Python.
- **Root cause:** Python on Windows has no time zone database.
- **Impact:** Reports could not show the required local time.
- **Correction:** Apply the US daylight saving rule directly (history.py:102).
- **Status:** Corrected
- **Regression test:** test_eastern_daylight_saving_boundaries covers both changes in 2026 and spring 2027.
- **Remaining limit:** Must be replaced if the law changes.

## JS-13 (Medium)

Failures and held rows were invisible.

- **Where:** report.py
- **Evidence:** No sheet listed them.
- **Root cause:** Not implemented.
- **Impact:** A refused employer looked the same as an employer with no jobs.
- **Correction:** Added the Failures and Held for review sheets.
- **Status:** Corrected
- **Regression test:** test_workbook_has_failures_held_rows_and_long_text passes.
- **Remaining limit:** None known.

## JS-14 (Medium)

Employment type and work arrangement were dropped.

- **Where:** main.rs:54, legacy.py:22
- **Evidence:** Lever, Workday and Oracle supply both. iCIMS supplies employment type.
- **Root cause:** No columns existed.
- **Impact:** Later matching would have to guess them from text.
- **Correction:** Two new columns. Older databases are upgraded when opened.
- **Status:** Corrected
- **Regression test:** test_older_database_is_upgraded passes on a copy of the baseline.
- **Remaining limit:** Greenhouse supplies neither field.

## JS-15 (Medium)

The scope check did not cover board URLs.

- **Where:** main.rs:550
- **Evidence:** validate_config compared only platform, feed and sample.
- **Root cause:** Rust did not fetch boards before.
- **Impact:** An edited board URL could send requests outside the pilot.
- **Correction:** Compare the board URL with the compiled copy.
- **Status:** Corrected
- **Regression test:** config_scope_and_queue_lock_are_enforced passes.
- **Remaining limit:** None known.

## JS-16 (Low)

A possible repost was labelled "Verified original posting timestamp".

- **Where:** history.py:93
- **Evidence:** classify ignored the repost event.
- **Root cause:** Missing case.
- **Impact:** Misleading label. The row was already kept out of the strict list.
- **Correction:** Separate label.
- **Status:** Corrected
- **Regression test:** Checked in test_distinct_job_on_a_shared_requisition_is_new.
- **Remaining limit:** None known.

## JS-17 (Low)

Long text vanished from Excel cells.

- **Where:** report.py:36
- **Evidence:** XlsxWriter skips strings above 32,767 characters.
- **Root cause:** No length handling.
- **Impact:** No stored row was affected. The longest text in the baseline has 16,615 characters.
- **Correction:** Shorten for Excel only. The database keeps the full text.
- **Status:** Corrected
- **Regression test:** test_workbook_has_failures_held_rows_and_long_text passes.
- **Remaining limit:** Text above the limit is cut in the workbook.

## JS-18 (Low)

robots.txt parsing was too loose.

- **Where:** browser.py:51, 88
- **Evidence:** A blank or partial agent name matched ours, and the file was cut at 64 KiB.
- **Root cause:** Substring comparison.
- **Impact:** The wrong rule group could be applied.
- **Correction:** Match the full product name and read up to 512,000 bytes.
- **Status:** Corrected
- **Regression test:** test_robots_and_affiliation and robots_rules pass.
- **Remaining limit:** None known.

## JS-19 (Medium)

Twelve Flexport warehouse jobs are outside the US view.

- **Where:** legacy.py:33, main.rs:104
- **Evidence:** Locations such as "Dallas Warehouse" name no country. For ten of the twelve, the office records name none either.
- **Root cause:** The source does not state it.
- **Impact:** The US sheet shows 103 Flexport jobs where a person might count up to 115.
- **Correction:** Decide whether a reviewed list of warehouse names may count as US evidence.
- **Status:** Open, needs a decision
- **Regression test:** None.
- **Remaining limit:** Rows are stored with us=0.

## JS-20 (Low)

Dependency advisories.

- **Where:** Cargo.lock
- **Evidence:** OSV lists chrono and fxhash as unmaintained, and the bundled SQLite 3.46.0 for CVE-2026-119375.
- **Root cause:** Upstream status.
- **Impact:** The SQLite issue needs a hostile database and WAL file on this computer. JobScout opens only its own files and does not use WAL.
- **Correction:** Move to a newer sqlx release in a separate change.
- **Status:** Open, not exploitable here
- **Regression test:** None.
- **Remaining limit:** sqlx 0.9.1 exists. Whether it includes the fix was not checked.

## JS-21 (High)

iCIMS pages state no job count.

- **Where:** Found during correction
- **Evidence:** Employer 61 showed 22 jobs against 40 seen earlier. The pages alone could not settle which was right.
- **Root cause:** The portal shows only "Page 1 of 2".
- **Impact:** A short list could pass as complete.
- **Correction:** Compare with the sitemap named in robots.txt (src/boards.rs:291).
- **Status:** Corrected
- **Regression test:** icims_pages_and_detail includes a sitemap mismatch. Live: 22 of 22 and 21 of 21.
- **Remaining limit:** If a site has no sitemap, only the page numbers are checked.

## JS-22 (Low)

Chromium ran without its sandbox.

- **Where:** browser.py:466
- **Evidence:** Playwright leaves the sandbox off unless asked.
- **Root cause:** Default setting.
- **Impact:** Less protection against a hostile page.
- **Correction:** Turn it on (browser.py:243).
- **Status:** Corrected
- **Regression test:** Live probes of employers 27 and 31 passed with it on.
- **Remaining limit:** None known.

## JS-23 (Medium)

A single-page probe counted as a board baseline.

- **Where:** history.py:134
- **Evidence:** The first full scan after a probe would have marked every job as new.
- **Root cause:** The baseline test ignored the scope of earlier runs.
- **Impact:** Hundreds of false new jobs.
- **Correction:** Compare board runs only with board runs.
- **Status:** Corrected
- **Regression test:** test_detail_probe_is_not_a_board_baseline passes.
- **Remaining limit:** None known.
