# Bug register

Baseline: commit `3264443`. Line numbers under "Where" refer to that commit. Line numbers under "Correction" refer to the corrected code.

43 issues, all corrected. JS-19, JS-20 and JS-24 to JS-32 belong to the development phase after the audit, JS-33 to JS-42 to the matching phase, and JS-43 to the validation. Each entry names what remains.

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
| JS-19 | Medium | Corrected | Twelve Flexport warehouse jobs were outside the US view. |
| JS-20 | Low | Corrected for Rust | Dependency advisories. |
| JS-21 | High | Corrected | iCIMS pages state no job count. |
| JS-22 | Low | Corrected | Chromium ran without its sandbox. |
| JS-23 | Medium | Corrected | A single-page probe counted as a board baseline. |
| JS-24 | High | Corrected | Jobs without an official job number were rejected, sometimes with their whole board. |
| JS-25 | High | Corrected | The daily list used a rolling 24-hour window and exact times only. |
| JS-26 | High | Corrected | Some portals move jobs between pages while they are read. |
| JS-27 | High | Corrected | Some portals state more jobs than they show. |
| JS-28 | High | Corrected | A repeated job on a page was accepted as proof of a complete list. |
| JS-29 | Medium | Corrected | Workday limits requests across all its customers. |
| JS-30 | Low | Corrected | The demo failed when its database already existed. |
| JS-31 | Medium | Corrected | Jobs of the original Siemens employer were held by mistake. |
| JS-32 | High | Corrected | Unchanged jobs were reported as modified on the next scan. |
| JS-33 | High | Corrected | 15,227 jobs had no known location although the portal data proved most of them. |
| JS-34 | High | Corrected | Requirement lines were taken for section headings. |
| JS-35 | High | Corrected | "Must be a U.S. citizen" did not reject a job. |
| JS-36 | Medium | Corrected | Preferred qualifications counted as mandatory in descriptions without line breaks. |
| JS-37 | High | Corrected | A preference inside a requirement made the whole requirement optional. |
| JS-38 | High | Corrected | A posting without a recognised requirements section could pass unchecked. |
| JS-39 | Medium | Corrected | "10 years, including 3 years as a manager" was read as a requirement of 3 years. |
| JS-40 | Medium | Corrected | The relevance filter set aside fitting titles and kept licensed professions. |
| JS-41 | High | Corrected | A second scan on the same day could drop a job that the day's file had delivered. |
| JS-42 | Low | Corrected | The second file was named "date not proven" although it also holds jobs with a proven date. |
| JS-43 | High | Corrected | One posting repeated on a later page refused the whole board. |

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

Twelve Flexport warehouse jobs were outside the US view.

- **Where:** legacy.py, main.rs
- **Evidence:** Locations such as "Dallas Warehouse" name no country.
- **Root cause:** The job itself does not state it.
- **Impact:** The US sheet showed 103 Flexport jobs instead of 115.
- **Correction:** locations.json lists reviewed site names, each with an official source (rules.py).
- **Status:** Corrected
- **Regression test:** test_rules.py.
- **Remaining limit:** A new warehouse name stays in the Unknown location sheet until it is reviewed.

## JS-20 (Low)

Dependency advisories.

- **Where:** Cargo.lock
- **Evidence:** OSV listed the bundled SQLite 3.46.0 for CVE-2026-119375, and chrono and fxhash as unmaintained.
- **Root cause:** Upstream status.
- **Impact:** The SQLite issue needs a hostile database and WAL file on this computer.
- **Correction:** sqlx 0.9.1 with SQLite 3.54.1.
- **Status:** Corrected for Rust
- **Regression test:** Full test suite, and an older database read by the new version.
- **Remaining limit:** Python 3.12.5 brings SQLite 3.45.3, which is still affected. chrono and fxhash remain unmaintained.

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

## JS-24 (High)

Jobs without an official job number were rejected, sometimes with their whole board.

- **Where:** history.py, src/boards.rs, src/portals.rs, legacy.py
- **Evidence:** AdventHealth (5) lists jobs whose address ends in "_-1". The second one was taken for a repeated job and the scan of about 4,000 jobs failed.
- **Root cause:** The posting number was required and was the only key.
- **Impact:** None of AdventHealth's 4,019 jobs could be stored, although only 9 of them lack a number. All 4,019 were stored in pilot01.
- **Correction:** identity.py finds or derives a stable key. Official numbers stay blank when the employer gives none.
- **Status:** Corrected
- **Regression test:** test_identity.py (13 tests) and Rust adapter tests.
- **Remaining limit:** If a job without a number or its own address changes title, it becomes a new job.

## JS-25 (High)

The daily list used a rolling 24-hour window and exact times only.

- **Where:** report.py
- **Evidence:** One platform in the pilot publishes exact first-publication times, so the list stayed empty.
- **Root cause:** The rule did not match the aim of a daily list.
- **Impact:** Dated and "Posted Yesterday" jobs were never listed.
- **Correction:** Calendar window in New York time with seven evidence classes (rules.py). The old rule remains as an option.
- **Status:** Corrected
- **Regression test:** test_rules.py, including both daylight saving changes.
- **Remaining limit:** Most portals state the start of the current posting, not the first publication.

## JS-26 (High)

Some portals move jobs between pages while they are read.

- **Where:** src/portals.rs
- **Evidence:** Phenom (7) needed three passes to show all 303 jobs. In the next run four passes showed 302, and the scan failed as it should.
- **Root cause:** The sort order is not stable on the server.
- **Impact:** A scan could miss jobs and fail, or count one twice.
- **Correction:** Up to eight passes, joined until the stated total is reached. Anything less fails.
- **Status:** Corrected
- **Regression test:** Rust adapter tests.
- **Remaining limit:** More requests on such boards.

## JS-27 (High)

Some portals state more jobs than they show.

- **Where:** employers.json, history.py
- **Evidence:** Taleo: employers 60, 70, 81 and 86. City of Hope: employer 64.
- **Root cause:** Portal behavior.
- **Impact:** Calling such a list complete could later mark open jobs as removed.
- **Correction:** These employers are marked partial. Their lists add jobs and never remove any.
- **Status:** Corrected
- **Regression test:** test_a_partial_list_never_removes_a_job in test_rules.py.
- **Remaining limit:** Closed jobs on these boards stay listed.

## JS-28 (High)

A repeated job on a page was accepted as proof of a complete list.

- **Where:** src/portals.rs, found before release
- **Evidence:** On Dallas ISD (70) the pages start again from the first one. At City of Hope (64) a repeat hides another job.
- **Root cause:** The rule compared rows, not different jobs.
- **Impact:** A false complete scan.
- **Correction:** Rule removed. Only different jobs count.
- **Status:** Corrected
- **Regression test:** Rust adapter tests.
- **Remaining limit:** None known.

## JS-29 (Medium)

Workday limits requests across all its customers.

- **Where:** src/main.rs
- **Evidence:** Requests to one employer caused HTTP 429 at others.
- **Root cause:** The limit was kept per host, and every employer has its own host.
- **Impact:** Many employers failed in one run.
- **Correction:** One gate per platform domain, five seconds apart. A 429 stops the platform for that run.
- **Status:** Corrected
- **Regression test:** tenants_on_one_host_share_a_rate_gate and a_rate_limit_stops_the_platform_for_the_run.
- **Remaining limit:** A first full run takes longer.

## JS-30 (Low)

The demo failed when its database already existed.

- **Where:** jobscout.py
- **Evidence:** The second demo run found no new events.
- **Root cause:** Repeated input is ignored by design.
- **Impact:** A false error for the user.
- **Correction:** The demo starts with a fresh database.
- **Status:** Corrected
- **Regression test:** JobScout.cmd demo twice.
- **Remaining limit:** None known.

## JS-31 (Medium)

Jobs of the original Siemens employer were held by mistake.

- **Where:** rules.py, found in the full run
- **Evidence:** Postings name "469g Siemens Healthcare Diagnostics Inc.". The reviewed name has no code in front.
- **Root cause:** The names were compared with the company code included.
- **Impact:** Jobs of employer 89 stayed in Held for review.
- **Correction:** A leading code of three digits and a letter is ignored in the comparison. The name is stored as published.
- **Status:** Corrected
- **Regression test:** test_hiring_entity.
- **Remaining limit:** Varian and other group companies stay held. They are not on the reviewed list.

## JS-32 (High)

Unchanged jobs were reported as modified on the next scan.

- **Where:** history.py, found in the second full run
- **Evidence:** 20 jobs of employer 81 and one of employer 4 were called modified. No stored field differed.
- **Root cause:** When a scan did not read the country, the stored US result was used as if the portal had stated it.
- **Impact:** False changes, and the location evidence "portal country field" for jobs placed by locations.json.
- **Correction:** Only a country that the portal itself stated is carried to the next scan (stated_us in history.py).
- **Status:** Corrected
- **Regression test:** test_our_own_us_conclusion_is_not_a_portal_statement fails without the correction. Live: 841 of 841 jobs of employer 81 unchanged in run pilot04.
- **Remaining limit:** None known.

## JS-33 (High)

15,227 jobs had no known location although the portal data proved most of them.

- **Where:** rules.py, history.py, src/boards.rs, src/portals.rs
- **Evidence:** Offline check of the pilot01 to pilot04 database: 13,200 of them can be placed from stored data.
- **Root cause:** Each job was judged alone. The place field of iCIMS, Avature and City of Hope lists was not read.
- **Impact:** Most Workday jobs never reached the US sheets.
- **Correction:** Evidence from other jobs of the same portal, from the job address and from reviewed employer-wide rows. The list readers now take the place field.
- **Status:** Corrected
- **Regression test:** test_codes_that_prove_a_country_and_codes_that_do_not, test_other_jobs_of_the_same_portal_prove_a_place, test_a_stored_unknown_place_is_solved_by_a_later_job.
- **Remaining limit:** About 5,200 jobs rest on an employer-wide statement. The workbook names that source for each job.

## JS-34 (High)

Requirement lines were taken for section headings.

- **Where:** fields.py, found by the new matching tests
- **Evidence:** "Minimum of seven (7) years of experience" and "Experience with BI tools, SAP or BPC a plus" disappeared from the requirements. The second one also turned the lines after it into preferences.
- **Root cause:** The heading patterns accepted any short line that starts or ends with such words.
- **Impact:** A mandatory requirement could be missed.
- **Correction:** A line with years, a known tool, or "is a plus" is no heading.
- **Status:** Corrected
- **Regression test:** test_rejections, test_a_preference_in_the_middle_ends_no_section.
- **Remaining limit:** A heading in unusual words is not recognised. Its lines stay in the section before it.

## JS-35 (High)

"Must be a U.S. citizen" did not reject a job.

- **Where:** match.py, found before the first shortlist
- **Evidence:** The test sentence passed as qualified.
- **Root cause:** The dots of "U.S." ended the sentence for the search pattern.
- **Impact:** A job closed to visa holders could have been recommended.
- **Correction:** The abbreviation is protected while sentences are read.
- **Status:** Corrected
- **Regression test:** test_rejections. In all 1,618 US descriptions stored at that time, every sentence with these words that did not reject a job was listed and read. None was a missed requirement.
- **Remaining limit:** New wordings are possible. Read the posting before you apply.

## JS-36 (Medium)

Preferred qualifications counted as mandatory in descriptions without line breaks.

- **Where:** match.py, found by the new matching tests
- **Evidence:** "Preferred Qualifications" was split between its two words.
- **Root cause:** The splitter looked at single words.
- **Impact:** Suitable jobs could be rejected.
- **Correction:** The whole heading is kept together.
- **Status:** Corrected
- **Regression test:** test_a_text_without_line_breaks_is_split_at_its_headings.
- **Remaining limit:** None known.

## JS-37 (High)

A preference inside a requirement made the whole requirement optional.

- **Where:** match.py, found by reading the first qualified jobs of run m02
- **Evidence:** "7+ years of relevant Finance experience, preferably in Commercial Finance" passed with 3.6 years. "3+ years of relevant experience in finance/accounting required" was not compared with the resume.
- **Root cause:** One word such as "preferably" excluded the full line. "Relevant" hid the named field of work.
- **Impact:** Two of five jobs were qualified by mistake. None was delivered.
- **Correction:** Only the preferred part of a line is left out. A named field of work must appear in paid work for the required time, or the job goes to review.
- **Status:** Corrected
- **Regression test:** test_a_preference_inside_a_requirement, test_a_named_field_of_work_must_be_shown.
- **Remaining limit:** The list of fields is short. Other fields are judged by the known duties and tools only.

## JS-38 (High)

A posting without a recognised requirements section could pass unchecked.

- **Where:** match.py and fields.py, found by reading the first qualified jobs of run m02
- **Evidence:** A Siemens Healthineers posting lists its requirements under "Your Expertise". IFRS knowledge was not checked.
- **Root cause:** An unknown heading meant that no requirement was found, and nothing found counted as nothing missing.
- **Impact:** One of five jobs was qualified without a check. It was not delivered.
- **Correction:** Two more headings. Without a requirements section a job goes to review and never to the shortlist.
- **Status:** Corrected
- **Regression test:** test_without_a_requirements_section_nothing_is_qualified.
- **Remaining limit:** Such jobs need a look by hand.

## JS-39 (Medium)

"10 years, including 3 years as a manager" was read as a requirement of 3 years.

- **Where:** match.py, found by comparing outcomes before and after the new rule for years
- **Evidence:** "10+ years of SAP functional experience, including a minimum of 3+ years leading teams" was not rejected with 3.6 years.
- **Root cause:** Of several numbers in a sentence the smallest counted, which is right for alternatives only.
- **Impact:** About 20 jobs stood under "below minimum" instead of "rejected". None had qualified.
- **Correction:** With "including", "of which" or "with at least" the largest number counts, unless the sentence also names a degree.
- **Status:** Corrected
- **Regression test:** test_rejections.
- **Remaining limit:** With a degree in the same sentence the smallest number still counts, so such a job may pass the check for years.

## JS-40 (Medium)

The relevance filter set aside fitting titles and kept licensed professions.

- **Where:** matching.json, match.py and src/boards.rs, found by the owner
- **Evidence:** "Supply Chain Surgical Specialist" was set aside. "Program Manager - Supply Chain Resiliency (RN)" was kept.
- **Root cause:** Words such as "supply chain" and "analyst" were missing from the list that protects a title, and that list also outweighed a licensed profession.
- **Impact:** 3 of 17,192 US jobs were left out by mistake and 15 were kept by mistake. None had qualified.
- **Correction:** The missing words were added. A new list `licensed` is checked first.
- **Status:** Corrected
- **Regression test:** title_cases.json, read by only_clearly_unrelated_titles_are_set_aside (Rust) and test_unrelated_titles_are_stored_but_not_matched (Python).
- **Remaining limit:** The filter knows whole words of the title only. "Behavior Analyst" counts as fitting, although that work needs a certificate too.

## JS-41 (High)

A second scan on the same day could drop a job that the day's file had delivered.

- **Where:** match.py, found by the owner
- **Evidence:** The file for the jobs outside the window was rebuilt from the jobs that qualify now. A job that had closed or no longer qualified was missing afterwards. The Shortlist had a file for each scan instead, and repeated nothing from the earlier one.
- **Root cause:** The delivery record of the day was deleted and not read.
- **Impact:** Possible loss of a job from a file not read yet. Not seen with real jobs.
- **Correction:** Both files are written once per day from the delivery record plus the new jobs. A job delivered in one file is not repeated in the other.
- **Status:** Corrected
- **Regression test:** test_a_second_scan_on_the_same_day_loses_no_delivered_job.
- **Remaining limit:** The file does not say that a job has closed since. A file that is open in Excel cannot be replaced. The run then stops with a message and records nothing as delivered for it.

## JS-42 (Low)

The second file was named "date not proven" although it also holds jobs with a proven date.

- **Where:** match.py, found by the owner
- **Evidence:** A job posted on 10 December stood in `Qualified_date_not_proven_2026-12-14.xlsx`.
- **Root cause:** The name described one of two groups.
- **Impact:** Misleading name. The columns were correct.
- **Correction:** New name `Qualified_outside_window_DATE.xlsx`. The note on the job title says "No reliable posting date" or "Posted YYYY-MM-DD, before the window".
- **Status:** Corrected
- **Regression test:** test_the_note_on_the_title_states_the_date.

## JS-43 (High)

One posting repeated on a later page refused the whole board.

- **Where:** src/boards.rs, history.py
- **Evidence:** cal-day01, 14 December 2026: "employer 79: board scan: partial board: posting R1001715 repeated on page 90". Nothing of Capital One was stored.
- **Root cause:** A board that changes during a long scan shifts its pages, and any repeated posting counted as a broken scan. Oracle boards were also refused when their total changed during the scan.
- **Impact:** A large, busy board could be missing for a whole day.
- **Correction:** A repeated posting is skipped and the scan goes on. When the count differs from the stated total by up to 5 percent, the board is read once more. If it still differs, it is stored as a partial list, which removes nothing. The same page twice stops the scan. A partial read now also counts as an earlier read, so the next one can still report new jobs.
- **Status:** Corrected, not yet seen live
- **Regression test:** a_posting_repeated_on_page_90_does_not_refuse_the_board, a_count_that_differs_is_read_once_more, and test_a_whole_board_with_a_slightly_wrong_count_removes_nothing.
- **Remaining limit:** The second reading takes as long as the first, several minutes for Capital One. Boards under 20 jobs must match exactly.
