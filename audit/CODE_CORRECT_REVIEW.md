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

## Considered and not done

- No settings for the limits. They are constants until someone needs to change them.
- No rewrite of the configuration check that exists in both languages. It is repetitive but works.
- No removal of `chrono`. It is unmaintained, not vulnerable, and used for timestamps only.
- No resume matching. It is out of scope for this phase.
