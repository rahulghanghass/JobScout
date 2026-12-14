# Change log

## Sitemap reader, branch `dev/matching`

- **New reader:** `src/sitemap.rs` reads job pages named in a sitemap, as a partial list that never removes jobs. It obeys robots.txt and stops at the first refusal or challenge. Jobs read before that are kept, and the run still reports the failure.
- **Other campuses:** job pages of other units are stored as out-of-scope links in the `candidates` table, not as jobs.
- **Gap report:** the log names job numbers missing among the 50 newest of a sitemap.
- **Settings:** employers.json accepts `sitemap` and `units`. Employers 1, 16, 66, 73 and 85 stay restricted, with new notes.

## Validation, branch `dev/matching`

- **Paging (JS-43):** a posting repeated on a later page no longer refuses a Workday, Oracle or iCIMS board. A count that is nearly right is read once more and then stored as a partial list.
- **Calendar validation:** restarted with a new frozen copy and an empty database.

## Matching phase, branch `dev/matching`

- **Locations:** rules.py learns from the other jobs of a portal, from the job address and from reviewed employer-wide rows. `history.py locate` does this for stored jobs.
- **Reading order:** recent and relevant jobs first, with a skill search on large Workday boards. Jobs abroad are not opened.
- **Hiring companies:** entities and official sources for all shared boards that can be read.
- **Matching:** match.py, matching.json, sponsors.json, the `match` action and `--resume`.
- **Report:** "Shortlist" is now "Newly discovered". New sheet Matching. The personal list is a file of its own with seven columns: company, title, link, level, sponsorship, location, minimum qualifications.
- **Delivery:** tables `recommended` (Shortlist) and `recommended_undated` (Qualified_outside_window), filled only after the file is complete. One file of each per day. A second scan on the same day keeps every job delivered before.
- **Relevance filter:** clearly unrelated titles are stored, but neither described nor matched. Fitting words win over unrelated ones, and licensed professions are always out. boards.rs and match.py share the lists in matching.json and the examples in title_cases.json.
- **Years of experience:** open wording counts all professional experience. Fewer years in a named area mean review. Only too little experience in total, a licensed profession or an unknown system reject.
- **Lock:** two copies of this version cannot read portals at the same time.
- **Corrections:** JS-33 to JS-42.
- **Not changed:** research workbooks, history.sqlite, Pilot_results.xlsx, captured responses, and the validation copy.

## Development phase, branch `dev/pilot-100`

- **Daily list:** calendar window in New York time, seven date evidence classes, Shortlist, Recent Postings and New without date. The strict 24-hour rule is optional.
- **Identifiers:** identity.py. Jobs without an official number are kept, and official numbers are stored apart from JobScout IDs.
- **Employers:** employers.json covers all 100 employers, each with one of six statuses.
- **Readers:** `src/portals.rs` for iCIMS Jibe, Taleo, SuccessFactors, Phenom, PageUp, Avature, BambooHR, Trakstar and the City of Hope site. Workday boards above 2,000 jobs are read by job family.
- **Partial lists:** they add jobs and never remove any.
- **Locations:** locations.json with reviewed site names and their sources.
- **Hiring companies:** shared boards are released per posting, and the relation to the H-1B employer is shown.
- **Derived fields:** fields.py and the table `job_fields`.
- **Report:** coverage.py writes Employer_coverage.xlsx.
- **Database:** SQLite 3.54.1, new columns, and descriptions stored once. Older databases are upgraded when opened.
- **Not changed:** research workbooks, history.sqlite, Pilot_results.xlsx and captured responses.

## Audit phase

Branch `audit/2026-12-13`. The starting point is tagged `audit-baseline-20261213` (commit 3264443).

## Collector

- New `src/boards.rs`: full Workday, Oracle and iCIMS boards with robots.txt, totals and descriptions. Used with `--boards`.
- Time limits for child processes.
- Failures are stored in the queue database.
- SCOUT_DB and SCOUT_QUEUE are required.

## History

- Bad data is quarantined instead of blocking later runs.
- New repost rule, a 24-hour rule for removals, and separate baselines for boards and single pages.
- Two new columns, `employment` and `arrangement`. Older databases are upgraded when opened.
- SCOUT_ACCEPT_LOSS accepts a checked mass loss for one run.
- New York time.

## Report and launcher

- New sheets: Failures and Held for review. New columns: New York time, employment and arrangement.
- The report is written even when some employers fail.

## Browser

- Two-page discovery was removed. The Rust board reader replaces it.
- Stricter robots.txt matching, and the Chromium sandbox is on.

## Unchanged

Employer research, captured responses, history.sqlite, Pilot_results.xlsx and employers.json are identical to the baseline.

## Live data

The earlier live database was backed up to `runs/backup`. After a heading fix, the 187 Tulane jobs stored by this audit's first run were deleted and collected again. No earlier data was deleted.
