# Code Correct review

The `code-correct` skill was found, loaded at level "full" before any code was changed, and applied to every correction. It was not reinstalled or modified.

| Rule | How it was applied |
|---|---|
| Fix the root cause once | Stuck batches were fixed in the shared writer, not per platform. |
| Reuse what exists | Board scans use the existing retry, rate limit, queue, quarantine and history code. |
| Delete before adding | About 240 lines of browser pagination were removed from browser.py, because the Rust board reader replaces them. |
| No new dependencies | None added. The New York time rule is a few lines instead of a time zone package. |
| Keep validation and error handling | Every board scan checks robots.txt, host, identifiers and totals. |
| New logic leaves a test | Seven Rust tests were added, and the Python suite grew from 16 to 29. |
| Mark known shortcuts | Four `shortcut:` comments: 200 descriptions per run, weekly description refresh, primary country on Workday, and the US daylight saving rule. |

## Development phase after the audit

| Rule | How it was applied |
|---|---|
| Fix the root cause once | Missing job numbers are handled in identity.py for every platform, not in each reader. |
| Reuse what exists | New readers use the existing retry, limit, robots.txt, checkpoint and history code. |
| Delete before adding | The UKG reader was removed when robots.txt turned out to disallow its request. Descriptions are no longer copied into the event log. |
| Dependencies | One added: tzdata, because Windows has no time zone data for Python. It replaces the hand-written New York rule. sqlx was updated. |
| Keep validation | A list counts as complete only when its different jobs equal the stated total. |
| New logic leaves a test | test_rules.py, test_identity.py and test_fields.py, and a Rust test for every reader. |

The review also removed one rule of its own making (JS-28), because it could have called an incomplete list complete.

## Considered and not done

- No settings for the limits. They are constants until someone needs to change them.
- No rewrite of the configuration check that exists in both languages. It is repetitive but works.
- No removal of `chrono`. It is unmaintained, not vulnerable, and used for timestamps only.
- No resume matching. It is out of scope. Its input fields are prepared in `job_fields`.
- No new database index. All lookups already use one, and the only full scan takes 50 ms.
