# Architecture review

## Update after the development phase

The structure is the same. `src/portals.rs` holds the new readers, and identity.py, rules.py and fields.py hold rules that were inside history.py or did not exist. Measured on the full run of 60 employers:

- 23,696 jobs, about 1 hour 40 minutes with at most 20 descriptions per employer, 33 MB history file.
- Workday takes nearly all of that time. Its employers share one limit of one request every five seconds.
- Descriptions are now stored once (point 3 below). All lookups use an index.

More Workday employers therefore mean a proportionally longer run. The projection below assumed separate limits and is too optimistic for Workday.

## Structure

- **Rust** (`src/main.rs`, `src/boards.rs`): requests, rate limits, retries, feeds, full boards, queue and recovery.
- **Python** (`history.py`, `report.py`, `browser.py`): history rules, Excel and single-page browser probes.
- **SQLite:** a queue file and a history file. Each employer batch is stored in the queue before history is written, so a crash does not lose a finished batch.

The split is sound and was kept. Board reading moved from Chromium to plain requests, which removes a browser launch for eight employers.

## Scaling: a projection, not a measurement

Assumptions: 100 jobs per employer and 25 requests per employer per day (1 robots.txt, 5 list pages, 14 weekly re-reads and 5 new jobs). At 3 seconds per request that is 75 seconds per employer. Storage is about 10 KB per job, because the average description has 5,165 characters and is stored twice.

| Employers | Requests per day | Time with 3 at once | Needed at once for 24 hours | Storage after first load |
|---:|---:|---:|---:|---:|
| 100 | 2,500 | 0.7 h | 1 | 0.1 GB |
| 1,000 | 25,000 | 7 h | 1 | 1 GB |
| 8,828 | 221,000 | 61 h | 8 | 9 GB |
| 51,015 | 1,275,000 | 354 h | 45 | 51 GB |

## What must change before growth

1. **Configuration.** The 23 employers are fixed in both languages on purpose. Growth needs one reviewed employer table.
2. **Concurrency.** Three employers at once is enough for 1,000. Most employers have their own host, so raising it is simple. Shared hosts such as Greenhouse and Lever still need one limit per host, which already exists.
3. **Storage.** New and changed jobs store the full description twice. Keep one copy before reaching 8,828 employers.
4. **Known-job list.** It is loaded into memory at the start. Load it per employer before reaching 51,015 employers.
5. **Platforms.** The Workday, Oracle, iCIMS, Greenhouse and Lever readers are reusable. The other portals need their own readers.

## Resume matching

The current design can support it without a rewrite. Descriptions are stored as plain text with a stable key and source link. Matching can be a separate Python step that reads `active_us` and writes its own table.

What it needs:

- Split mandatory from preferred qualifications in the description text.
- Reject jobs that fail a mandatory requirement before scoring.
- Score the rest with the planned weights (35, 30, 15, 10 and 10) and a minimum of 80.
- Label resume entries as professional, project or coursework.
- Keep H-1B history in its own table and show it beside the score, not inside it. Past filings do not confirm current sponsorship.

None of this was built.
