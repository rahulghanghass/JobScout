> Start with START_HERE.md. This is the technical reference. Use the Windows launcher to keep the supplied baseline separate from live runs.

# Pilot job discovery | 13 December 2026

**Current behavior is described in the next six sections. "What ran" further down is the record of the first version.**

## Daily result: the calendar window

A run lists US jobs published from 12:00 AM New York time of the previous calendar day up to the last successful scan. The window is computed on every run and follows daylight saving time. A run on 13 December at 7:30 PM covers 12 December 12:00 AM to 13 December 7:30 PM.

`rules.py` sorts every job into one evidence class:

| Class | Meaning | Can be recent |
|---:|---|---|
| 1 | Verified original publication timestamp | Yes |
| 2 | Verified publication date | Yes |
| 3 | Employer-reported relative date, such as Posted Yesterday | Yes |
| 4 | Verified repost or republication | No |
| 5 | Newly observed, no date evidence | No, separate sheet |
| 6 | Updated existing job | No |
| 7 | Unknown, contradictory or future date | No |

A plain date or a label never gets an invented time. Oracle, Workday, iCIMS and most others publish the start of the current posting, which is stored as "current posting start" and not as original publication. SuccessFactors refreshes its dates, so they prove nothing. The raw value, its source field, the basis and a confidence level are stored with each job.

The workbook has these sheets: Newly discovered (recent jobs that no earlier run listed), Matching (every evaluated job with its score and reasons), Recent Postings, New without date, Reposts, Unknown location, Held for review and others. Add `--strict` for the former rule of exact timestamps in the last 24 hours.

## Job identifiers

A job is never dropped because the employer shows no number. `identity.py` uses, in order: the official posting ID, the official requisition ID, the identifier in the job address, a hash of the cleaned address (`JS-URL-...`), or a hash of employer, title, location and department (`JS-CUSTOM-...`). The workbook shows the JobScout ID, both official IDs, the source and the confidence in separate columns. Official columns stay blank when the employer gives nothing. If a number appears later, it is added to the stored job. An unclear match stays a separate job and is marked ambiguous.

## Locations and employers

A location counts as US or foreign only with evidence, and the workbook shows which. In this order:

1. The portal's own country field.
2. The location text: a country, a state name, a state code beside a ZIP code, or forms such as US-CA-Fresno. "City, CA" alone proves nothing, because CA, DE and IN are also countries.
3. `locations.json`: reviewed site names, each with an official source. A name counts for its own employer only.
4. Other jobs of the same portal: the same place had a country there, or at least three "City, ST" places were all in the US and none abroad.
5. The place in a Workday job address, judged by the rules above.
6. A reviewed row named `*` in `locations.json`: all sites of that employer are in the US. This is the weakest evidence, because it speaks about the employer and not about the job.

Anything else goes to the Unknown location sheet. Jobs in several places are read from all places, not only the first. `history.py locate` applies steps 4 to 6 to stored jobs without any request.

Some portals serve a whole company group. Their jobs are held until the posting itself names a verified hiring company. The relation to the original H-1B employer is shown beside the job. Each group in employers.json has its reviewed company names (`entities`) and the official sources (`affiliation`). Some groups name only a brand or no company at all. Their jobs are released with that statement, and the record of the original employer is never presented as theirs.

## Derived fields

`fields.py` copies lines about duties, required and preferred qualifications, education, experience, skills, citizenship, clearance, work authorization and sponsorship into the table `job_fields`. Every value is quoted from the stored description. An empty field means that nothing was found, not that nothing is required.

## Resume matching

`match.py` compares each listed US job that has a description with one resume in Markdown. It uses the word lists in `matching.json` and fixed rules. No AI service is called, and the resume stays on this computer.

    .\JobScout.cmd match --folder live --resume C:\path\resume.md

`match` reads stored jobs only. `collect` does the same at its end when it gets `--resume`, when SCOUT_RESUME is set, or when `private/resume.md` exists. That folder is ignored by git and left out of the package. The resume needs `##` sections named Skills, Professional Experience, Projects, Education and Certifications, and entries such as `### Data Analyst | Employer | Jan 2025 – Present`.

**Unrelated titles are set aside.** A job whose title names a clearly unrelated occupation, such as nursing, is stored, but its description is not read and it is not matched. The lists `unrelated` and `related` in `matching.json` decide, together with the titles, skills and duties there. A title with a fitting word such as analyst, data, budget, supply chain or informatics stays, even beside an unrelated one: "Supply Chain Surgical Specialist". The list `licensed` (RN, Nurse, Pharmacist, Technologist) comes first: such a title is always set aside, because the license is mandatory. So does every title that the lists do not know, which keeps the filter broad for government jobs. The Overview sheet and the `match` command show the count.

**Mandatory checks come first.** A job is rejected when the posting requires a tool, license or degree that the resume lacks, citizenship, a security clearance, or work without sponsorship now or later. Preferred items never reject a job. When a requirement cannot be decided by rule, or asks only for knowledge of something that the resume does not show, the job goes to review and not to the shortlist.

**Years of experience.** All professional experience counts when the wording is general or open ("or related field", "or similar", "comparable", "equivalent", "analytical role"). A job is rejected on years only when all professional experience together is too short, or when the years belong to a licensed profession or to a system that the resume does not show at all. When the resume shows a named area for fewer years than asked, the job goes to review.

**Score, 100 points.** Responsibilities 35, required skills 30, experience and seniority 15, industry 10, preferred qualifications 10. The weight of a part that the posting does not state is shared among the others. Evidence from paid work counts fully, a certificate 75 percent, a skill that is only listed or shown in a personal project 50 percent, coursework 25 percent. Projects and coursework never add months of experience. The shortlist starts at 80 points.

| Result | Meaning |
|---|---|
| qualified | Passed every mandatory check and reached 80 points |
| below minimum | Not rejected, fewer than 80 points |
| review | A mandatory item is unclear at 80 points or more, or the posting says too little to be scored |
| rejected | The posting states a requirement that the resume does not meet |

**Delivery.** Each run writes two files with the same seven columns: Company or Organization, Job Title, Job Link, Matching Level, Sponsorship, Location, Minimum Qualifications Match. Matching Level is Exceptional (95 to 100), Very strong (90 to 94), Strong (85 to 89) or Suitable (80 to 84). The last column names every requirement that is unmatched or uncertain, or says "All stated minimums met".

* `Shortlist_DATE.xlsx`: qualified jobs of the calendar window (table `recommended`).
* `Qualified_outside_window_DATE.xlsx`: all other qualified jobs (table `recommended_undated`). The note on the job title says "No reliable posting date" or "Posted YYYY-MM-DD, before the window".

DATE is the New York day of the scan. A second scan on the same day writes the day's files again: every job delivered earlier that day stays, also when it has closed or failed a check since, and new ones are added. A failed check then shows in the last column. Close the files in Excel before a run, because Windows does not let an open file be replaced.

A job counts as delivered only after its file is complete. Appearing in Recent Postings or Newly discovered changes nothing. A job delivered on one day does not return on a later day, in neither file, also not as a repost of the same requisition and title.

**H-1B evidence.** `sponsors.json` is taken from the Pilot 100 sheet of the research workbook. It stands apart from the score. Past filings do not show that a job offers sponsorship now. When a posting names another company of the group, the text says whose record it is.

## First version

This package contains the Rust collector source, a working Python reference and history engine, captured public data and a reproducible Excel report. No application, sign-in, matching, AI evaluation or recurring task was performed. The selected employer IDs are zero-based positions in the 100-employer reviewed pilot. Add two to locate the corresponding Pilot 100 Excel row. The original workbook is unchanged.

## What ran

* The in-app browser read both public JSON boards and 21 known detail pages. first.json contains the first two payloads. evidence.json includes page text, application evidence, pagination and follow-up times. The two later parsed payloads matched their respective initial payloads by JSON serialization, so only equality flags and timestamps are stored. History replay reconstructs those identical second reads. One parallel refresh reported a browser timeout before the bodies were read. Browser caching cannot be ruled out. No independent next-day collection was observed.
* Flexport supplied 227 rows matching its total, including 103 explicit US, 94 US requisition values and 103 US first_published timestamps with offsets. It also had updated_at values, which are separate. Latest US first publication was 2026-12-12 00:47:09 UTC. Greenhouse documents the post field at https://docs.greenhouse.io/job-board.html . This tests the posting, not the underlying requisition's first creation. One embedded application form was inspected. Other Greenhouse detail links are retained without assuming they are direct applications.
* DataLab USA supplied 14 US rows, 14 posting IDs, 14 applyUrl values and no distinct requisitions or publication timestamps. One hosted page linked to its supplied application URL. No form was filled out. Lever's array lacks a separate total. No independent proof of tenant-wide coverage is available.
* Both boards returned description bodies for every posting. The parser decodes HTML and joins Lever sections and salary descriptions. This measures presence and captures source text, without independent line-by-line verification on each hosted page. Explicit US means Lever country US, Greenhouse United States or U.S. Remote. Ambiguous locations stay outside the US view. Raw data still includes those listings.
* 117 US posts group into 65 Flexport and 14 DataLab keys. Four Flexport groups span different US titles. Inspect Groups before treating key counts as distinct openings. No qualifying original posting in the 24 hours ending 2026-12-13 21:31:41.534 UTC. No actual changes between the board reads. The 21 page samples do not enter these figures.
* The page tests checked previously identified titles and identifiers against rendered text or URL. Employer attribution and normalized locations use earlier workbook context. No fresh full-board enumeration for these samples. Some links are login or pre-application routes. Page text can include menus, repeated text, iframe accessibility formatting and placeholders. Group sites, CBRE general interest language and unclear geography are flagged. Date labels without evidence of an original publication are retained verbatim. The 40 Global Partners Workday links represent two consecutive pages out of 1,832 advertised results. Only links are retained for pagination, with no exact initial page times. They are not 40 confirmed openings for Global GP.
* On `2026-12-13`, the Rust primary engine (`rustc 1.100.1`, `Cargo.lock` included) compiled cleanly, passed `19` unit/async transport and queue tests plus `clippy -D warnings`, achieved 100% field parity (`241` shared IDs, `0` diffs across all `10` fields) against Python in both offline replay (`0.0538s` / `15.90 MiB` Rust vs `0.2245s` / `36.43 MiB` Python) and live HTTP retrieval (`0.9145s` / `26.21 MiB` Rust with SQLite persistence vs `1.049s` / `38.16 MiB` Python fetch-only), and passed forced post-commit crash recovery and invalid-payload quarantine tests. Fifteen of the 21 browser-configured portals (including generalized 2-page discovery on Workday `18`, Oracle `8` & `68`, and classic iCIMS `31` & `61` yielding `201` candidate links) succeeded live under Playwright, while 6 portals (`13, 25, 30, 66, 85, 89`) halted cleanly at `robots.txt`, WAF, HTTP `403`, or HTTP `429` restrictions. See `STATUS.md` for full evidence and remaining limitations; unattended multi-day production readiness is not claimed.

* After that run, an audit replaced two-page discovery with full board reading and corrected 21 defects. See the audit folder. Its results replace the test counts, timings and portal results in the previous item.

## Low-level commands for developers

Extract to a writable folder and open PowerShell there. Use Python 3.11+ and, for the Rust path, current stable Rust with Cargo and a native linker/C compiler for SQLite. The Python replay and tests use the standard library. Excel needs XlsxWriter. Install Playwright and its browser only for authorized browser probes.

    python -m venv .venv
    $env:PYTHON = (Resolve-Path .venv\Scripts\python.exe).Path
    $env:PYTHONUTF8 = "1"
    & $env:PYTHON -m pip install -r requirements.txt
    & $env:PYTHON -m unittest -v
    New-Item -ItemType Directory -Force runs\dev | Out-Null
    $env:SCOUT_DB = "$PWD\runs\dev\history.sqlite"
    $env:SCOUT_QUEUE = "$PWD\runs\dev\checkpoints.db"
    $env:SCOUT_REPORT = "$PWD\runs\dev\results.xlsx"
    & $env:PYTHON history.py replay
    & $env:PYTHON report.py
    cargo test
    cargo build --release
    & $env:PYTHON compare.py

The supported Windows launcher in START_HERE.md writes into runs instead. Every command that opens a history database needs SCOUT_DB, so the supplied history.sqlite cannot be changed by accident. compare.py writes benchmark.json unless SCOUT_METRICS is set. The supplied history.sqlite already includes the captured observations. Replay is idempotent at the same timestamps. For production validation start a fresh database in a separate extracted folder to avoid mixing old captures and new observations. Never switch databases while queue records are pending. Use the same working directory for all commands.

    $run = (Get-Date).ToUniversalTime().ToString("yyyyMMdd-HHmmss")
    .\target\release\scout.exe collect $run --boards 2> collection.jsonl
    & $env:PYTHON history.py strict
    & $env:PYTHON report.py

Reuse the identical run ID on interruption. Use a fresh ID for each new collection. Run one collector at a time. Without --boards the collector contacts only the two configured public feeds. For the independent Python fallback run the following instead of the Rust collection.

    & $env:PYTHON reference.py

To reproduce the captured strict filter use the exact observation end.

    & $env:PYTHON history.py strict 2026-12-13T21:31:41.534Z

The CLI uses the current UTC clock by default. The workbook anchors to the latest successful board observation. Check Collections for stale sources before using any output. Strict emits one representative per employer and group, while the workbook displays qualifying posting variants. Empty output cannot establish absence outside the successful sources.

## Optional browser probes

Only use where browser automation is permitted. Do not use a browser to work around denials. Review the 21 sample routes in employers.json before enabling this option. The flag includes feeds, so avoid immediately following another collection. A single diagnostic probe prints JSON without writing history.

    & $env:PYTHON -m playwright install chromium
    & $env:PYTHON browser.py 18

`browser.py` reads one known job page per portal. It checks robots.txt before launching Chromium, blocks disallowed subrequests on the target host and never removes jobs.

## Full boards

`--boards` reads every posting of the employers marked "Full board supported" in employers.json, and all that the portal shows for those marked "Partial retrieval supported". `src/boards.rs` handles Workday, Oracle and classic iCIMS. `src/portals.rs` handles iCIMS Jibe, Taleo, SAP SuccessFactors, Phenom, PageUp, Avature, BambooHR, Trakstar and the City of Hope site. `src/sitemap.rs` reads a sitemap and its job pages. No employer uses it at present.

* employers.json is the only configuration. The Rust program contains a copy from build time and refuses a file that differs, so a change needs a rebuild.
* robots.txt is read first. A refusal, a challenge, a disallowed path or a 403 stops that employer. A 429 stops the whole platform for the rest of the run.
* A full scan counts only when the number of different jobs equals the stated total. Some portals shuffle jobs between pages. Their list is read up to eight times until the total is reached.
* A posting that comes again on a later Workday, Oracle or iCIMS page is skipped, and the scan goes on. If the number of different jobs then differs from the total by up to 5 percent, the board is read once more. If it still differs by up to 5 percent, the board is stored as a partial list. A larger gap, or the same page twice, is an error and changes nothing.
* A partial list adds and updates jobs. It never marks a job as missing or removed.
* Workday counts stop at 2,000. Larger boards are read group by group when two filters agree on the total.
* At most 200 descriptions are read per employer and run. Recent jobs with a title from `matching.json` come first, then older ones, then other recent jobs. Large Workday boards are also searched for the main skills. Jobs that the portal places abroad are not read. Set SCOUT_MAX_DETAILS to a number from 0 to 5000 to change this. The rest follow on later runs. Stored descriptions are read again once a week.
* Each description is saved as soon as it is read. Repeat the same run ID after an interruption to continue.
* `--only 5,10` limits a run to some employers. `--folder dev` keeps its database, log and reports in runs\dev.

## State and recovery

Rust reads up to six platforms at once and one employer at a time per platform, with a shared Reqwest pool and one Governor gate per platform domain, at least three seconds apart (five for Workday). Increase seconds in employers.json for stricter limits. Redirects, 403, 429 and Retry-After responses stop that feed without automatic retries. Connection failures, timeouts and transient 502/503/504 statuses have up to three attempts with four and eight second backoff. Tracing emits structured JSON to stderr. Browser errors do not trigger feed retries.

SQLx checkpoints a normalized employer batch in `checkpoints.db` before Python writes `history.sqlite`, while holding an exclusive OS lock on `checkpoints.db.lock` to reject overlapping runs and enforcing a `25 MiB` HTTP body cap. The bridge uses JSON over stdin, not shell interpolation. Pending batches are retried on startup. An interrupted pre-checkpoint fetch must be repeated. Completed employer keys skip repeat fetches on resume. A crash after history commit but before checkpoint completion is safe because `(employer, observation time)` is unique in `runs` and idempotently acknowledged on replay. If `history.py stdin` rejects a snapshot (`exit 3`, e.g. empty, malformed or `>30%` depleted), Rust atomically archives the full payload and reason into `quarantine(k, payload, reason, at)`, marks `done=2` in `queue` without causing false removals, fails the offending run with the employer ID, and leaves subsequent new run IDs unblocked. Transient writer failures (`exit != 0, 3`) remain `done=0` for retry. List pages are not checkpointed. Descriptions are.

* runs records successful board or detail observations. jobs holds the current per-posting state. events holds one entry per job and scan. For a change it also keeps the replaced values. The current text is only in jobs. vacancies groups active_us by employer plus requisition, falling back to posting ID. Multiple locations and shared IDs retain independent histories. candidates is a separate partial-link ledger.
* Baseline rows never count as new. A removed ID returning is a possible repost. Removal needs two consecutive accepted board misses and at least 24 hours since the job was last seen. A new posting on a known requisition is a possible repost only when the title repeats or an earlier posting of that requisition has gone. Empty, invalid, clearly total-mismatched and unusually depleted snapshots are rejected. Large-loss protection triggers above 30 percent for boards with at least ten tracked IDs. After checking the portal yourself, set SCOUT_ACCEPT_LOSS to the employer ID for one run to accept a real drop. Lever has no count guarantee. Removal means absent from the feed, not confirmed filled. Detail-only probes cannot remove jobs. Page formatting can create apparent modifications.
* In the optional strict report, only timezone-aware, nonfuture Greenhouse first_published values count. Date-only values can be classified separately and never pass. A changed original timestamp is held for review. Updates, creation, detection and observation are separate. Event status and date reliability are distinct columns. A newly observed item with a published time retains the stronger publication evidence. The original time is still available when a record is modified. The time window is open at the lower bound and closed at the end.
* Back up the data before changing configuration. Do not reassign IDs. No application workflow is included.

## Fairness of the benchmark

Run compare.py after building the release executable. It uses both initial payloads in fresh processes, compares posting IDs, ten normalized fields and coverage, and reports wall seconds, peak process working set and failures in benchmark.json. The reference reuses the previous Python feed function in legacy.py. Matching the reference indicates agreement, not independent truth. Use compare.py --live for separate direct HTTP measurements on the two boards with a temporary Rust database. This overwrites http.json. Run report.py afterward. Live measurements include different work (Rust also checkpoints and writes history). They are sequential, may see changes and exclude child memory. Compare replay for parser differences. No fabricated values replace missing results. Direct Python failure here reflects local name resolution only.

The controlled tests run in memory. They exercise baselines, observed changes, removals, return, shared keys, idempotence, bad input, mass loss, date boundaries, failed detail validation and replay. No simulated jobs are written to the supplied database. The next validation gate is a successful Rust build, field agreement on both captures, and repeated permitted collections across different days. No expansion of the pilot is implied.
