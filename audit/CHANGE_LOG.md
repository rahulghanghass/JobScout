# Change log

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
