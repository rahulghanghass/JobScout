# Evidence and limitations | 2026-12-14

## Current status

Ready for a limited supervised pilot. Not certified for unattended daily use, because all live evidence comes from 13 and 14 December 2026.

### What works

- All 100 pilot employers are configured: 49 with a whole board, 11 with partial retrieval, 11 with restricted access, 4 on an unsupported platform, 14 for manual review and 11 without a confirmed portal.
- **Matching phase (branch `dev/matching`, database `runs/match`, 14 December 2026).** Run m02 read all 55 boards. One, AdventHealth, stopped one job short of its total, was rejected and succeeded when the run was repeated. Run m03 read 11 boards again: no job lost, none twice.
- **Locations.** Of 15,227 jobs without a known location, 14,558 are now US, 272 abroad, 2 both, and 395 still unknown. After m03, 393 of all 23,727 jobs are unknown.
- **Descriptions.** 5,422 jobs have one, compared with 1,748 before. Relevant titles and recent jobs are read first.
- **Shared boards.** Every shared board that can be read has reviewed company names. Held jobs fell from 7,044 to 4,975.
- **Matching.** 3,248 US jobs with a relevant title were compared with the resume: 2 qualified, 1,775 below 80 points, 1,181 rejected, 290 for review. All qualified jobs were read by hand. The first reading found three false matches out of five, which led to JS-37 and JS-38.
- **Personal shortlist.** Empty for the window of 13 and 14 December: none of its 40 recent jobs qualified. The two qualified jobs lie outside the window (one from 10 December, one without a posting date). They were delivered on 14 December in the second file, now named `Qualified_outside_window_DATE.xlsx`.
- **Validation, 14 December 2026.** val-day02 read 10 of 10 boards. A first attempt of the calendar version read 54 of 55 boards and stored 21,426 jobs. Capital One was refused because one posting came twice (JS-43). That is corrected and tested offline, not yet live.
- **Validation schedule, 14 to 18 December 2026.** The calendar validation starts again on 14 December at 7:30 PM New York time with `cal-day01`, run alone, an empty database and the corrected code, frozen in `C:\Users\rahul\JobScout-calendar`, branch `validation/calendar`. From 15 to 18 December both versions run each day at 7:30 PM: the audited version first, from `val-day03`, and the calendar version after it has ended, from `cal-day02`. Both finish on 18 December.
- **Relevance filter.** 9,156 of 17,192 US jobs have a clearly unrelated title or a licensed profession in it. They are stored, but neither described nor matched. 1,739 of them already had a description from before the filter. None of those had qualified, and the highest score was 71.
- **Stable identifiers.** All 23,705 JobScout IDs of the pilot database are unchanged, including the nine without an official number.
- Run pilot01 read all 60 supported employers without a failure: 49 whole boards, 6 partial lists and 5 known pages. It stored 23,696 jobs in about 1 hour 40 minutes.
- Run pilot02 read 17 of them again. It found 9 new jobs and 2 that had gone from the lists. One employer (Honda, 7) failed, was corrected and passed in pilot03.
- The calendar shortlist held 29 US jobs after pilot01 and 34 after the later runs. No job was listed twice.
- All 23,705 jobs have a JobScout ID. For 9 AdventHealth jobs the employer gives no number at all. They are stored, kept the same ID on the next run and are treated like any other job. Before the correction they stopped the whole AdventHealth board of about 4,000 jobs.
- The older audited version ran day 1 of the five-day validation: 10 of 10 boards.

### What does not work yet

- **Descriptions.** 4,788 US jobs with a relevant title have no description yet and cannot be matched. They follow on later runs.
- **Weaker location evidence.** 2,278 jobs count as US because the employer officially states that all its sites are there. The workbook names this source for each job.
- **Rule-based matching.** It knows the words in `matching.json` and nothing else. It can miss a requirement in unusual words, and it can undervalue a suitable job. Read each posting before you apply. No US job was checked by a second person.
- **The dated Shortlist with real jobs** was tested with fixtures only, because no job qualified inside the window.
- **Titles only.** The relevance filter sees nothing but the title. An office job with a clinical title that names no listed word is set aside unread.
- **Dates.** Only Greenhouse states a first publication. Most portals state the start of the current posting, which can be a repost. SuccessFactors boards (2, 4, 34 and 58) and Unifi (0) give no usable date, so their jobs enter `Qualified_outside_window` and never the dated Shortlist.
- **Shared boards.** 4,975 jobs are still held. Their postings were not read yet, because only relevant titles are opened on boards with too many jobs, or they name a company that is not on the reviewed list.
- **Partial lists.** Closed jobs on employers 60, 64, 70, 81, 82 and 86 stay listed.
- **40 employers** cannot be read. PLATFORM_COVERAGE.md gives the reason for each.
- **Not observed live:** a removal, which needs two runs at least 24 hours apart, a confirmed repost, and a normal weekday.
- **Permission.** robots.txt is checked on each run, but nobody has reviewed the terms of use of the sites.

Test details are in `audit/TEST_RESULTS.md`, and the open work in `audit/REMAINING_TASKS.md`.

## Earlier record

Everything below was written before the audit. Where it differs, the text above and the files in `audit` are correct.

### Validated locally and live (2026-12-13)

### Toolchain and automated test suites
- **Environment**: Windows x86_64, `Python 3.12.5`, `rustc 1.100.1 (20ddd0171 2026-11-25)`, `cargo 1.100.1 (3acc79c0c 2026-11-05)` (`x86_64-pc-windows-gnu` with MinGW-W64 `gcc 16.2.0`), `xlsxwriter==3.2.9`, `playwright==1.66.0`, `greenlet==3.5.6`, and Playwright Chromium.
- **Supplied baseline preserved**: `history.sqlite`, `first.json`, `evidence.json`, `Pilot_results.xlsx`, `benchmark.json`, `http.json`, `employers.json`, and `research/**` remain byte-identical to the initial archive (`262` job rows, `117` `active_us`, `79` `vacancies` groups, `25` `runs`, `503` `events`, `103` US original publication clocks, `0` strict 24h hits at `2026-12-13T21:31:41.534Z`).
- **Rust build & static analysis**: `cargo check --all-targets`, `cargo fmt --all -- --check`, `cargo clippy --all-targets -- -D warnings`, and `cargo build --release --locked` all pass with zero errors and zero warnings. Real `Cargo.lock` committed and packaged.
- **Rust unit & async transport tests (`19/19` passing)**: Covers captured counts/clocks (`227` Flexport / `103` US, `14` DataLab / `14` US), partial Greenhouse totals, Lever `createdAt` non-promotion, wrong schema, empty feed rejection, malformed date pass-through, Lever cursor/paginated response refusal, HTTP `401`/`403`/`404`/`301`/`429`/`Retry-After` non-retry, transient `502`/`503`/`504` + timeout/connect retry with exponential backoff (`4s`, `8s`) and exhaustion reporting employer ID, `25 MiB` body cap (both `Content-Length` and chunked stream over local TCP), TLS handshake failure classification, pilot feed allowlist enforcement, per-host shared `governor` rate limiters across tenants, non-checkpointing of failed fetches, config scope immutability, OS file lock refusal on overlapping runs, and quarantine table preservation.
- **Python & end-to-end recovery tests (`16/16` unittests + legacy `test_pilot.py` + `JobScout.cmd parity` passing)**:
  - Forced process termination (`SIGKILL` / `TerminateProcess`) *after* `history.py stdin` commits a repeat observation (`t2 > t1`) to SQLite and *before* `checkpoints.db` marks `done=1`, followed by resume: verified `0` duplicate events (`468` events across `3` runs), consistent `listed` status (`misses=0`), and zero loss of `last_seen` (`227` Flexport rows retained `first_seen=t1` and `last_seen=t2`).
  - Pending invalid payload quarantine (both a `>30%` depleted Flexport snapshot and a malformed DataLab payload): verified non-zero exit identifying employers `80` and `63`, atomic archival into `quarantine(k, payload, reason, at)` (`done=2` in `queue`), **zero false removals or misses** (`241` `listed`, `117` `active_us`), blocking of the quarantined run ID on retry, and clean unblocking of subsequent new run IDs without clearing the queue.
  - Wrong `SCOUT_DB` binding against an existing `checkpoints.db` and overlapping collector execution against `{SCOUT_QUEUE}.lock` both rejected with non-zero exit.
  - Clean archive extraction into a path containing spaces verified end-to-end (`Install.cmd --quiet`, `JobScout.cmd integrity`, `JobScout.cmd demo`, and `JobScout.cmd build`).

### Rust vs. Python benchmarks (`2026-12-13`)

| Mode | Runtime | Wall Seconds | Peak Working Set (MiB) | Postings / US | Failed Boards | Shared IDs / Field Mismatches |
|---|---|---:|---:|---:|---:|---|
| Offline captured replay (`runs/validation/benchmark.json`) | Python 3.12.5 | `0.2245` | `36.43` | `241` / `117` | `0` | `241` shared, `0` ID mismatches, `0` diffs across all 10 fields |
| Offline captured replay (`runs/validation/benchmark.json`) | Rust 1.100.1 (`release`) | `0.0538` | `15.90` | `241` / `117` | `0` | (~4.2x faster, ~2.3x lower peak memory) |
| Live direct HTTP (`runs/live/http.json`, temp DB) | Python 3.12.5 (fetch + parse) | `1.0490` | `38.16` | `241` / `117` | `0` | `241` shared, `0` ID mismatches, `0` diffs across all 10 fields |
| Live direct HTTP (`runs/live/http.json`, temp DB) | Rust 1.100.1 (fetch + parse + SQLx queue + SQLite commit) | `0.9145` | `26.21` | `241` / `117` | `0` | Includes `checkpoints.db` + `history.py` persistence (child RSS excluded) |

*Note*: `compare.py` was updated to invoke `sys._base_executable` on Windows so `GetProcessMemoryInfo` measures the real Python interpreter process rather than the ~4.5 MiB `.venv` launcher stub. Cold first execution of a freshly linked unsigned `scout.exe` on Windows can incur ~1.2 s of one-time OS/Defender PE scan overhead before settling at ~0.05 s warm.

### Live feed retrieval and semantic audit (`2026-12-13T22:32Z` – `22:35Z`)
- Verified `robots.txt` permission on `boards-api.greenhouse.io` (`Disallow: /embed/` only), `api.lever.co` (`Allow: /`, `Crawl-delay: 1`; our minimum interval is `3s`), `job-boards.greenhouse.io`, and `jobs.lever.co`.
- Ran `JobScout.cmd compare-live`, `JobScout.cmd collect --run-id day01`, idempotent offline resume of `--run-id day01` (skipped network fetches via completed checkpoints with zero duplicate events), and a second live collection `--run-id day01b` (`runs/live/history.sqlite` `pragma integrity_check = ok`, `4` runs, `482` events: `241 baseline` + `241 existing`, `first_seen < last_seen` on all `241` rows).
- **Count & geography reconciliation**:
  - `80` Flexport (Greenhouse): `227` postings matching `meta.total == 227`; `103` explicit US (`United States` or `U.S. Remote`), `112` international, and **`12` warehouse-only location strings** (`Atlanta Warehouse`, `Chicago Warehouse; Phillipsburg Warehouse`, `Dallas Warehouse`, `San Bernardino Warehouse`, etc.) conservatively kept at `us=0` because no explicit country is stated.
  - `63` DataLab USA (Lever): `14` postings (`14` explicit `country == "US"`, `14` `applyUrl` values, `0` distinct requisition IDs, `0` publication timestamps).
  - **Duplicate / multi-title requisition groups**: `117` active US rows collapse into `79` `vacancies` groups (`65` Flexport + `14` DataLab). Four Flexport US requisition groups span distinct job titles (`req:675`, `req:P-10143`, `req:P-11692`, `req:P-12363`).
  - **Timestamps & strict 24h filter**: Latest Flexport US `first_published` was `2026-12-12T00:47:09+00:00` (`pid=8477952`, `Customs Associate`) vs latest `updated_at` `2026-12-12T19:17:37+00:00`; `0` postings fell inside the 24h strict window ending `2026-12-13T22:33:50Z`.
  - **Rendered-page spot checks (read-only, no form submissions)**: Four deterministic random active US postings (`8110297`, `8224715` on Flexport Greenhouse; `4e05ab46-4868-4612-83d3-bc4a8f3708a0`, `bcbca84c-35b2-4d7d-aa9b-e3a0405e8cf3` on DataLab Lever) returned HTTP `200` and matched SQLite titles, locations, description text, and application route presence.

### Generalized browser discovery and individual portal validation (`2026-12-13T22:39Z` – `22:50Z`)
- Generalized `browser.py` and `history.py` (`board_scans` + `candidates`) across **Workday**, **Oracle Recruiting Cloud**, and **iCIMS**, enforcing pre-Chromium RFC 9309 `robots.txt` wildcard + `Crawl-delay` checks, Playwright subrequest `robots.txt` route guards, CSP-safe isolated-world frame readiness (`*.icims.com` `in_iframe=1`), page-signature loop/overlap detection, explicit declared totals, raw extracted headings/affiliation flags separated from inherited labels, and strict non-removal on partial scans.
- Tested all **21** browser-configured employers individually (`15/21` succeeded live and committed cleanly into isolated `runs/live_browser/history.sqlite` with `201` discovered candidate links and `active_us` unchanged at `117`; `6/21` halted cleanly on access restrictions without bypass):

| ID | Pilot Employer | Platform | Live Outcome (2026-12-13) | Discovery / Restriction Evidence |
|---:|---|---|---|---|
| 80 | Flexport | Greenhouse | **Live feed OK** (`2` runs) | `227` rows (`meta.total` matched), `103` US, `201` req IDs, `227` `first_published` |
| 63 | DataLab USA | Lever | **Live feed OK** (`2` runs) | `14` rows (`14` US, `14` `applyUrl`, `0` publication clocks, no declared total) |
| 18 | The College of William and Mary | Workday | **Live probe + 2-page discovery OK** | `40` keys across `2` pages (`declared_total=95`), detail `Posted 2 Days Ago` |
| 8 | Tulane Educational Fund | Oracle Recruiting Cloud | **Live probe + 2-page discovery OK** | `50` keys across `2` batches (`declared_total=187`), `Posting Date 12/11/2026, 11:19 AM` |
| 68 | Meritor Heavy Vehicle Systems | Oracle Recruiting Cloud | **Live probe + 2-page discovery OK** | `50` keys across `2` batches (`declared_total=1046`), Cummins group review locked |
| 31 | University of St. Thomas | iCIMS | **Live probe + iframe discovery OK** | `21` keys on `1` iframe page, `Posted Date 3 days ago`, `apply` link extracted |
| 61 | Springs Window Fashions | iCIMS | **Live probe + 2-page iframe discovery OK** | `40` keys across `2` iframe pages (`pr=0`,`pr=1`), `apply` link extracted |
| 2 | Federal-Mogul Motorparts | DRiV board | **Live detail probe OK** | `10,861` chars, `2` apply links, DRiV group review locked |
| 14 | University of New Mexico | Cornerstone | **Live detail probe OK** | `6,640` chars, honored `robots.txt` `Crawl-delay: 10` |
| 26 | ALM First Analytics | BambooHR | **Live detail probe OK** | `6,224` chars, group review locked |
| 27 | MBTA | GovernmentJobs / NEOGOV | **Live detail probe OK** | `11,981` chars, `Opening Date 12/11/2026` (unpromoted) |
| 34 | Travel Guard Assist | Zurich group board | **Live detail probe OK** | `6,061` chars, Zurich group review locked |
| 38 | Lehigh University | PageUp | **Live detail probe OK** | `7,456` chars, `Advertised: December 09, 2026`, `3` apply links |
| 67 | Polyplex USA | UKG Pro | **Live detail probe OK** | `2,863` chars; `robots.txt` guard blocked disallowed `AnonymousSessionCheck` |
| 74 | The Cellular Connection | Dayforce | **Live detail probe OK** | `3,779` chars, `Posted Wednesday, December 9, 2026 at 12:00 AM` |
| 81 | Chicago Public Schools | Taleo | **Live detail probe OK** | `2,109` chars, `Posting Date: Dec 12, 2026, 10:20:11 AM` |
| 82 | University of Colorado | Avature | **Live detail probe OK** | `14,522` chars, `Date Posted: 11-Dec-2026`, `1` apply link |
| 66 | Missouri State University | PeopleAdmin | **Stopped (`robots.txt` Disallow)** | `jobs.missouristate.edu/robots.txt` specifies `User-Agent: *` / `Disallow: /` |
| 85 | CBRE | CBRE frontend | **Stopped (WAF challenge)** | `careers.cbre.com/robots.txt` returned HTTP `202` empty WAF challenge |
| 25 | Oticon (Demant / HearingLife) | iCIMS (custom frontend) | **Stopped (HTTP 403)** | `careers.us.demant.com/jobs` returned HTTP `403 Forbidden` to headless browser |
| 13 | Global GP | Workday (`wd1`) | **Stopped (HTTP 429)** | `global.wd1.myworkdayjobs.com/robots.txt` returned HTTP `429` |
| 30 | Detroit Diesel (DTNA) | Workday (`wd5`) | **Stopped (HTTP 429 / nav refusal)** | `dtna.wd5.myworkdayjobs.com` rate-limited / refused repeat automated navigation |
| 89 | Siemens Healthcare Diagnostics | Workday (`wd3`) | **Stopped (HTTP 429)** | `onehealthineers.wd3.myworkdayjobs.com/robots.txt` returned HTTP `429` |

## Remaining limitations — why unattended production readiness is NOT certified

1. **Single-day live observation window**: All live HTTP and Playwright runs executed on `2026-12-13`. Multi-day consecutive live runs (`day02`, `day03`, ...) are still required to observe organic new postings, edits, two-miss removals, and reposts in the wild rather than only in controlled tests.
2. **Do not run blanket `--browser` across all 21 portals**: Six of the 21 browser-configured employers (`13, 25, 30, 66, 85, 89`) are currently restricted by `robots.txt` (`Disallow: /` on `66`), WAF challenges (`85`), `HTTP 403` (`25`), or `myworkdayjobs.com` rate-limiting (`13, 30, 89`). Because `scout collect --browser` exits non-zero whenever any configured employer fails, blanket `--browser` runs will halt and report those restricted employers until an operator either obtains explicit site authorization or narrows browser execution to permitted portals.
3. **Single-tenant coverage per feed and single-tenant portals**: Within the fixed 23-employer validation cohort (and 100-employer pilot), Greenhouse (`80`) and Lever (`63`) each have only one verified tenant, Workday live discovery succeeded on one live tenant (`18`, plus baseline `13`) while three other Workday tenants (`13, 30, 89`) hit CDN `429` limits, classic iCIMS (`31, 61`) and Oracle Recruiting Cloud (`8, 68`) have two validated tenants each, and the other 10 portals have one tenant each. Outside employers were intentionally not added.
4. **Partial browser discovery vs. full board enumeration**: Bounded 2-page discovery on Workday (`40/95`), Oracle (`50/187` and `50/1046`), and iCIMS (`21` and `40`) records candidate URLs, page signatures, and declared totals without enumerating full boards or inferring job removals. Detail probes still rely on reviewed configuration labels for normalized title/location and remain isolated in `status='detail only'` outside `active_us`.
5. **Ambiguous geography, group brands, and publication clocks**: Twelve Flexport warehouse rows without explicit US country strings remain excluded from `active_us`; eight group/multi-brand portals remain locked under `review`; Lever and all browser portals lack timezone-qualified original publication timestamps and therefore never qualify for the strict 24-hour filter.
6. **Operational boundaries**: No scheduler, retention/backup rotation, resume matching, ranking, or application submission is included. Peak memory metrics in `compare.py` measure top-level processes and exclude child subprocesses (`history.py`, Chromium).

The files under `research/` remain historical inputs; do not run their network scripts as the main application.
