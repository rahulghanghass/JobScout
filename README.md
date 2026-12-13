> Start with START_HERE.md. This is the technical reference. Use the Windows launcher to keep the supplied baseline separate from live runs.

# Pilot job discovery | 13 December 2026

This package contains the Rust collector source, a working Python reference and history engine, captured public data and a reproducible Excel report. No application, sign-in, matching, AI evaluation or recurring task was performed. The selected employer IDs are zero-based positions in the 100-employer reviewed pilot. Add two to locate the corresponding Pilot 100 Excel row. The original workbook is unchanged.

## What ran

* The in-app browser read both public JSON boards and 21 known detail pages. first.json contains the first two payloads. evidence.json includes page text, application evidence, pagination and follow-up times. The two later parsed payloads matched their respective initial payloads by JSON serialization, so only equality flags and timestamps are stored. History replay reconstructs those identical second reads. One parallel refresh reported a browser timeout before the bodies were read. Browser caching cannot be ruled out. No independent next-day collection was observed.
* Flexport supplied 227 rows matching its total, including 103 explicit US, 94 US requisition values and 103 US first_published timestamps with offsets. It also had updated_at values, which are separate. Latest US first publication was 2026-12-12 00:47:09 UTC. Greenhouse documents the post field at https://docs.greenhouse.io/job-board.html . This tests the posting, not the underlying requisition's first creation. One embedded application form was inspected. Other Greenhouse detail links are retained without assuming they are direct applications.
* DataLab USA supplied 14 US rows, 14 posting IDs, 14 applyUrl values and no distinct requisitions or publication timestamps. One hosted page linked to its supplied application URL. No form was filled out. Lever's array lacks a separate total. No independent proof of tenant-wide coverage is available.
* Both boards returned description bodies for every posting. The parser decodes HTML and joins Lever sections and salary descriptions. This measures presence and captures source text, without independent line-by-line verification on each hosted page. Explicit US means Lever country US, Greenhouse United States or U.S. Remote. Ambiguous locations stay outside the US view. Raw data still includes those listings.
* 117 US posts group into 65 Flexport and 14 DataLab keys. Four Flexport groups span different US titles. Inspect Groups before treating key counts as distinct openings. No qualifying original posting in the 24 hours ending 2026-12-13 21:31:41.534 UTC. No actual changes between the board reads. The 21 page samples do not enter these figures.
* The page tests checked previously identified titles and identifiers against rendered text or URL. Employer attribution and normalized locations use earlier workbook context. No fresh full-board enumeration for these samples. Some links are login or pre-application routes. Page text can include menus, repeated text, iframe accessibility formatting and placeholders. Group sites, CBRE general interest language and unclear geography are flagged. Date labels without evidence of an original publication are retained verbatim. The 40 Global Partners Workday links represent two consecutive pages out of 1,832 advertised results. Only links are retained for pagination, with no exact initial page times. They are not 40 confirmed openings for Global GP.
* Python passed fourteen tests in the packaged revision. Shell HTTP attempts failed for both boards at DNS. Rust and Cargo were unavailable and package servers were inaccessible from the shell. Rust source, its tests, Python Playwright subprocess and end-to-end recovery queue remain uncompiled or unexecuted. No Rust performance, parity, production readiness or day-to-day reliability claim is supported.

## Low-level commands for developers

Extract to a writable folder and open PowerShell there. Use Python 3.11+ and, for the Rust path, current stable Rust with Cargo and a native linker/C compiler for SQLite. The Python replay and tests use the standard library. Excel needs XlsxWriter. Install Playwright and its browser only for authorized browser probes.

    python -m venv .venv
    $env:PYTHON = (Resolve-Path .venv\Scripts\python.exe).Path
    $env:PYTHONUTF8 = "1"
    & $env:PYTHON -m pip install -r requirements.txt
    & $env:PYTHON -m unittest -v
    & $env:PYTHON history.py replay
    & $env:PYTHON report.py
    cargo test
    cargo build --release
    & $env:PYTHON compare.py

The supported Windows launcher in START_HERE.md writes into runs instead. Direct scripts below can update supplied artifacts. Use a scratch copy. The supplied history.sqlite already includes the captured observations. Replay is idempotent at the same timestamps. To build an isolated copy, set $env:SCOUT_DB to a new filename before replay. For production validation start a fresh database in a separate extracted folder to avoid mixing old captures and new observations. Never switch databases while queue records are pending. Use the same working directory for all commands.

    $run = (Get-Date).ToUniversalTime().ToString("yyyyMMdd-HHmmss")
    .\target\release\scout.exe collect $run 2> collection.jsonl
    & $env:PYTHON history.py strict
    & $env:PYTHON report.py

Reuse the identical run ID on interruption. Use a fresh ID for each new collection. Run one collector at a time. The default contacts only the two configured public feeds. For the independent Python fallback run the following instead of the Rust collection.

    & $env:PYTHON reference.py

To reproduce the captured strict filter use the exact observation end.

    & $env:PYTHON history.py strict 2026-12-13T21:31:41.534Z

The CLI uses the current UTC clock by default. The workbook anchors to the latest successful board observation. Check Collections for stale sources before using any output. Strict emits one representative per employer and group, while the workbook displays qualifying posting variants. Empty output cannot establish absence outside the successful sources.

## Optional browser probes

Only use where browser automation is permitted. Do not use a browser to work around denials. Review the 21 sample routes in employers.json before enabling this option. The flag includes feeds, so avoid immediately following another collection. A single diagnostic probe prints JSON without writing history.

    & $env:PYTHON -m playwright install chromium
    & $env:PYTHON browser.py 13
    .\target\release\scout.exe collect $run --browser 2> browser-run.jsonl

The browser subprocess validates known detail text and IDs. Workday also attempts at most two listing pages, rejects overlap and stores links in candidates. These are a discovery sample with no removal inference. Other platforms only revisit the configured detail. Stale URLs, changed page markup, missing frames or access checks can fail a probe. Browser navigation delays apply to top-level requests, not Chromium subresources. No CAPTCHA solving or credential handling. Stop on any restriction and respect stricter site limits. No scheduling is enabled.

## State and recovery

Rust runs up to three employers concurrently with a shared Reqwest pool and Governor gates per host, at least three seconds apart. Increase seconds in employers.json for stricter limits. Redirects, 403, 429 and Retry-After responses stop that feed without automatic retries. Connection failures, timeouts and transient 502/503/504 statuses have up to three attempts with four and eight second backoff. Tracing emits structured JSON to stderr. Browser errors do not trigger feed retries.

SQLx checkpoints a normalized employer batch in checkpoints.db before Python writes history.sqlite. The bridge uses JSON over stdin, not shell interpolation. Pending batches are retried on startup. An interrupted pre-checkpoint fetch must be repeated. Completed employer keys skip repeat fetches on resume. A crash after history commit is safe because (employer, observation time) is unique. If validation rejects a pending batch, stop, back up both databases, inspect the queue payload and correct the cause before resuming. Pending failures can block subsequent runs. No mid-page checkpointing.

* runs records successful board or detail observations. jobs holds the current per-posting state. events holds new versions on change and lightweight entries for unchanged or missing posts. vacancies groups active_us by employer plus requisition, falling back to posting ID. Multiple locations and shared IDs retain independent histories. candidates is a separate partial-link ledger.
* Baseline rows never count as new. A different posting on a known requisition or a removed ID returning is a possible repost. Two consecutive accepted board misses are required for removal. Empty, duplicate, invalid, total-mismatched and unusually depleted snapshots are rejected. Large-loss protection triggers above 30 percent for boards with at least ten tracked IDs. Lever has no count guarantee. Removal means absent from the feed, not confirmed filled. Detail-only probes cannot remove jobs. Page formatting can create apparent modifications.
* Only timezone-aware, nonfuture Greenhouse first_published values enter strict time checks. Date-only values can be classified separately and never pass. A changed original timestamp is held for review. Updates, creation, detection and observation are separate. Event status and date reliability are distinct columns. A newly observed item with a published time retains the stronger publication evidence. The original time is still available when a record is modified. The time window is open at the lower bound and closed at the end.
* Back up the data before changing configuration. Do not reassign IDs. No matching, ranking or application workflow is included.

## Fairness of the benchmark

Run compare.py after building the release executable. It uses both initial payloads in fresh processes, compares posting IDs, ten normalized fields and coverage, and reports wall seconds, peak process working set and failures in benchmark.json. The reference reuses the previous Python feed function in legacy.py. Matching the reference indicates agreement, not independent truth. Use compare.py --live for separate direct HTTP measurements on the two boards with a temporary Rust database. This overwrites http.json. Run report.py afterward. Live measurements include different work (Rust also checkpoints and writes history). They are sequential, may see changes and exclude child memory. Compare replay for parser differences. No fabricated values replace missing results. Direct Python failure here reflects local name resolution only.

The controlled tests run in memory. They exercise baselines, observed changes, removals, return, shared keys, idempotence, bad input, mass loss, date boundaries, failed detail validation and replay. No simulated jobs are written to the supplied database. The next validation gate is a successful Rust build, field agreement on both captures, and repeated permitted collections across different days. No expansion of the pilot is implied.
