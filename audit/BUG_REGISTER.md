# Bug register (initial read-only audit, commit 3264443)

Line numbers refer to commit `3264443`, before any correction. Status is updated after correction.

| ID | Severity | Where | Finding |
|---|---|---|---|
| JS-01 | Critical | browser.py:298-389 | Board discovery stops after two pages on Workday, Oracle and iCIMS |
| JS-02 | Critical | history.py:219-222, legacy.py:15 | One malformed clock or field makes the writer exit 1; the batch stays pending and blocks every later run |
| JS-03 | High | browser.py:485-490 | Discovery is discarded whenever the one configured sample job has closed |
| JS-04 | High | browser.py, history.py:137-151 | Discovered links never become job records: no title, location, description or date |
| JS-05 | High | jobscout.py:200-204 | Any failing employer aborts the launcher before the report is written |
| JS-06 | High | history.py:182 | A new posting that shares a requisition with a different live job is called a repost and hidden from active_us and the strict filter |
| JS-07 | High | history.py:227-230 | The strict output prints one row per requisition, hiding other titles under that requisition |
| JS-08 | High | main.rs:483-487, 421-430 | Browser and history child processes have no timeout; one hang stops the collector |
| JS-09 | Medium | main.rs:608-611, reference.py:25 | Direct collect writes live data into the bundled baseline history.sqlite |
| JS-10 | Medium | history.py:199 | Two runs minutes apart are enough to mark a job removed |
| JS-11 | Medium | history.py:194 | A genuine drop above 30 percent blocks an employer permanently, with no operator override |
| JS-12 | Medium | report.py | No America/New_York times; zoneinfo has no data on this Windows Python |
| JS-13 | Medium | report.py | Failed collections and rows held for review do not appear in the workbook |
| JS-14 | Medium | main.rs:54, legacy.py:22 | Employment type and work arrangement are supplied by sources but dropped |
| JS-15 | Medium | main.rs:550 | The embedded scope check does not cover the board URL |
| JS-16 | Low | history.py:93 | A potential repost with a clock is labelled "Verified original posting timestamp" |
| JS-17 | Low | report.py:36 | Text above Excel's 32,767 character cell limit is dropped silently |
| JS-18 | Low | browser.py:51, 88 | robots.txt: substring and blank agent match; file cut at 64 KiB |
| JS-19 | Medium | legacy.py:33, main.rs:104 | Twelve Flexport warehouse jobs without a stated country are outside the US view |
| JS-20 | Low | Cargo.lock | Advisories: chrono and fxhash unmaintained; bundled SQLite 3.46.0 has a local-only WAL issue |
