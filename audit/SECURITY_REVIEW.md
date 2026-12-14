# Security review

No critical or high security issue was found.

| Area | Result |
|---|---|
| Secrets | None found by a pattern search of the tracked files (JSON files excluded) |
| TLS | Certificate checks are on. A failed handshake stops the request. |
| Redirects | Not followed by the Rust client. A browser page that ends on another host is rejected. |
| Request targets | Feeds are on a fixed list. Board requests must use HTTPS and the configured host. Board URLs are now covered by the scope check (JS-15). |
| Response size | 25 MiB limit in the Rust client, tested |
| SQL injection | Values from websites are always bound, never placed in SQL text |
| Commands | Child processes get argument lists and JSON on standard input. No shell is used. |
| Identifiers in URLs | Oracle job IDs may contain only letters, digits, hyphens and underscores. Tested. |
| Page content | Parsed as data. Excel formulas are off. Only https links become links. |
| Browser | The Chromium sandbox is now on (JS-22) |
| Logs | A stored failure reason is now one line, without the traceback and its local paths |
| Privileges | No administrator rights needed |
| Access rules | robots.txt is checked before board and browser reading. Refusals are recorded and not retried. |

## Dependencies

272 locked packages were checked again against the OSV database after the sqlx update, on 13 December 2026.

| Package | Advisory | Assessment |
|---|---|---|
| chrono 0.4.46 | RUSTSEC-2026-0543 | Unmaintained, no vulnerability |
| fxhash 0.2.1 | RUSTSEC-2025-0057 | Unmaintained, no vulnerability |

The SQLite advisory RUSTSEC-2026-0459 no longer applies to the Rust program (libsqlite3-sys 0.40.0, SQLite 3.54.1). OSV does not cover the SQLite 3.45.3 inside Python 3.12.5, which is still affected. The issue needs a hostile database and WAL file on this computer.

## Development phase

- Job identifiers from websites are used in a request only when they contain safe characters. Otherwise the job is stored without its description.
- A challenge page (HTTP 202 or a redirect to another site) counts as a refusal. Nothing is done to get past it.
- The UKG reader was removed because robots.txt disallows its request.

## Matching phase

- The resume is read at run time. Its path, name and text are not stored in the repository or sent anywhere. `private/` and `runs/` are ignored by git and left out of the package.
- `history.sqlite` in a live folder and the two workbooks quote single resume lines as evidence. Treat that folder as personal.
- The text of postings is compared with fixed patterns and never executed. Workbook cells are written as text, without formulas.

## Remaining risks

- The history file is not encrypted. With matching it also holds quoted resume lines.
- The robots.txt files of the two feed hosts were checked by hand in this audit. The collector does not check them on each run.
