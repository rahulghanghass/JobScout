# JobScout: work history

Everything done on this project from the first session to 14 December 2026, in order. Times are New York time. Commit numbers refer to this repository. Details are in the files named under each step.

## Summary

| Phase | Dates | Branch | Result |
|---|---|---|---|
| 0. Package received | 13 Dec | `main` | Original package stored unchanged as the baseline |
| 1. Audit | 13 Dec | `audit/2026-12-13` | 22-part audit, defects corrected, tag `audit-complete-20261213` |
| 2. Development, 100 employers | 13 to 14 Dec | `dev/pilot-100` | All 100 pilot employers configured, 60 readable, full pilot runs |
| 3. Matching | 14 Dec | `dev/matching` | Locations, descriptions, hiring companies, resume matching, shortlist |
| 4. Validation | 14 Dec onward | `dev/matching`, `validation/calendar` | Two versions side by side, five days, 14 to 18 Dec |
| 5. Capital One correction | 14 Dec | `dev/matching` | JS-43 corrected, calendar validation restarted |
| 6. Sitemap reader | 14 Dec | `dev/matching` | Reader built, switched off, because the portals refused it |

## 0. Package received, 13 December

- Opened the folder `C:\Users\rahul\jobSCOU` and stored the package as received (`61f04c4`).
- Added the first real `Cargo.lock`. The original source compiled, and its 3 Rust tests and parity passed unchanged (`8e5aa96`).
- Earlier hardening already in the package history: Rust transport and recovery, 19 Rust tests (`ba0200d`), browser discovery with robots.txt and crawl-delay guards (`8c2967a`), documentation and checksums (`3264443`, tag `audit-baseline-20261213`, branch `main`).

## 1. Audit, 13 December

Request: a 22-part audit with fixed rules: keep the Rust-first hybrid design, keep the original research, respect robots.txt and site limits, never bypass security, never treat partial scans as complete, never invent results, never claim production readiness without evidence, and stay within the 100-employer pilot.

| Commit | What |
|---|---|
| `6784cb7` | Findings recorded before any correction |
| `e029a18` | Whole Workday, Oracle and iCIMS boards read. Stuck batches, false reposts and early removals fixed |
| `cf91ccf` | iCIMS totals cross-checked, browser sandbox on, audit reports, documents refreshed. Tag `audit-complete-20261213` |

- Live runs audit01 (20 of 23 employers; 25, 66 and 85 refused) and audit02 (killed after 50 seconds on purpose, then resumed: 10 of 10).
- Clean installation tested from the ZIP in a folder with spaces in its name.
- Reports: `audit/BUG_REGISTER.md`, `audit/CHANGE_LOG.md`, `audit/TEST_RESULTS.md`, `audit/ARCHITECTURE_REVIEW.md`.

## 2. Development for 100 employers, 13 to 14 December

Request: a calendar window of postings, honest date evidence (no invented clock times for date-only postings), location rules, all 100 employers configured, and no partial collection shown as a whole board.

| Commit | What |
|---|---|
| `8ec85d6` | Calendar window, date evidence, location mapping, 100-employer configuration, whole-board readers |
| `32dde4f` | Shuffled and partial portals read honestly, SQLite patched, resume fields, new report |
| `0878cd6` | Jobs without an official number get a stable internal ID, which is never shown as an official number (correction asked for by the user). Coverage workbook added |
| `3cd42be` | Calendar window, IDs, configuration and five-day plan documented |
| `469abfb` | Siemens hiring companies matched by company code |
| `77aa67a` | Portal country statements kept apart from our own, shuffled boards read up to eight times, `Employer_coverage.xlsx`, final results |

- Run pilot01: 60 of 60 supported employers, 23,696 jobs, about 1 hour 40 minutes. pilot02: 17 again, 9 new and 2 gone. Honda failed once, was corrected and passed in pilot03.
- Status of the 100 employers: 49 whole board, 11 partial, 11 restricted, 4 unsupported platform, 14 manual review, 11 without a confirmed portal.

## 3. Matching, 14 December

Request: compare jobs with one resume without a paid AI service, and keep the multi-day validation apart from this work.

| Commit | What |
|---|---|
| `0783b7d` | Locations from portal evidence, relevant jobs read first, hiring companies on shared boards, resume matching, seven-column shortlist |
| `fd059db` | Only decisive questions kept for review |
| `a53db94`, `328bb67` | Requirement reading corrected: alternatives, preferences, mixed lines, named fields, postings without a requirements section |
| `76323e1` | Defects of this phase registered (JS-33 to JS-42) |
| `1432d61`, `7669275` | Results and limits documented, checksums |
| `a89091f` | Relevance filter, open rule for years, seven new columns, daily file of other qualified jobs |
| `8160992` | Fitting titles beat unrelated words, every job of the day kept, second file named `Qualified_outside_window_DATE.xlsx` |

- Runs m01 to m04 in `runs/match`. m02 read all 55 boards. 3,248 relevant US jobs compared: 2 qualified, both outside the window, both checked by hand.
- Unknown locations fell from 15,227 to 393. Jobs with a description rose from 1,748 to 5,422.

## 4. Validation, from 14 December

- Two frozen copies, never changed by later work: `C:\Users\rahul\JobScout-validation` (audited version, `cf91ccf`) and `C:\Users\rahul\JobScout-calendar` (calendar version, branch `validation/calendar`).
- `29f46c9` recorded the frozen copy. `8ea67de` recorded the runs of 14 December: val-day02 read 10 of 10 boards. The first calendar attempt read 54 of 55 boards and stored 21,426 jobs. Capital One was refused.

## 5. Capital One correction, 14 December

| Commit | What |
|---|---|
| `01ac604` | JS-43: a posting repeated on a later page no longer refuses a board. A count that is nearly right is read once more and then stored as partial. Calendar copy moved to this commit with an empty database |
| `53a7286` | Schedule: `cal-day01` alone on 14 Dec at 7:30 PM. 15 to 18 Dec: `val-day03` to `val-day06` first, then `cal-day02` to `cal-day05` |
| `de349fa` | Checksums regenerated, integrity passed |

- Branch `dev/matching` pushed to the private GitHub repository at `de349fa`.

## 6. Sitemap reader, 14 December

Request: read restricted employers through their sitemap where robots.txt allows it, stop at any refusal or challenge, and run one live trial of employers 1 and 16.

- `ce1e4d6`: `src/sitemap.rs` added. It reads job pages named in a sitemap as a partial list, never removes jobs, stores jobs of other campuses as out-of-scope links, and reports missing job numbers in the log. 53 Rust and 100 Python tests passed. Build, parity, demo and integrity passed.
- robots.txt checked from this computer: OU (1) allows the sitemap and job pages. MaineHealth (16) answered with a challenge (HTTP 403). Missouri State (66) and Boise State (73) disallow everything. CBRE (85) answered with a challenge (HTTP 202).
- Live trial `test01`: 0 jobs, 0 dates. OU refused the first job page with HTTP 202. All five employers stay restricted and the reader stays switched off.
- Pushed to GitHub at `ce1e4d6`. From 15 December, every finished task is pushed.

## Open work

See `audit/REMAINING_TASKS.md`. In short:

1. Finish the five-day validation, 15 to 18 December, 7:30 PM each day, run by the user.
2. After the validation: warn when the same employer is stored as partial on two days in a row.
3. Permission or an official feed for restricted employers.
4. Readers for Dayforce, Cornerstone, NEOGOV and Taleo Business Edition, where site rules allow.
5. A daily schedule with failure alerts and database backup.

## Session transcripts

The conversations that did this work, in readable form, are in `history/sessions/`:

| File | Covers |
|---|---|
| `2026-12-13_skill-install.md` | Installing the code-correct skill |
| `2026-12-14_audit-to-sitemap.md` | Phases 1 to 6: audit, development, matching, validation, Capital One correction and sitemap reader |

They keep every request and reply and each tool step with its description and the start of its command. Left out: tool output, reasoning, personal email addresses, phone numbers, the resume file, its owner's name and the details quoted from it, and conversations about other projects. The steps before the audit (section 0) were done before these sessions and are known only from the commits.

## 7. History kept up to date, 15 December

- `fcd0bb7`: this file. `6a30dbb`: redacted session transcripts in `history/sessions/`.
- From now on every finished task adds a section here, refreshes the transcripts and is pushed to GitHub.
- `history/clean.py` builds a transcript: `python history/clean.py SESSION.jsonl OUT.md "TITLE"`. It keeps requests, replies and tool steps, drops tool output and reasoning, and removes personal email addresses, phone numbers, the resume file, its owner's name and resume details.
