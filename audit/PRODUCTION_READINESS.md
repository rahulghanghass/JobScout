# Production readiness

**Classification: ready for a limited supervised pilot.**

The scores are judgements based on the evidence listed. They are not probabilities.

| Component | Score | Evidence and main gap |
|---|---:|---|
| Feed collection (Greenhouse, Lever) | 90 | Repeated live runs and full parity. One employer per platform. |
| Board collection (Workday, Oracle, iCIMS) | 80 | Eight boards complete in two runs. One day only. |
| Other portals | 25 | One known page each, no board reading |
| Job descriptions | 80 | Read for every job of the six employers not under review. Edits on Workday, Oracle and iCIMS are noticed within a week. |
| Posting dates | 85 | Strict rule tested at its boundaries. Only Greenhouse can qualify. |
| History and change tracking | 80 | Tested with fixtures. No live change observed yet. |
| Recovery | 90 | Killed and resumed live without loss or duplicates |
| Security | 85 | No exploitable issue found. Terms of use not reviewed. |
| Windows setup | 80 | Clean install tested on a computer that already had the tools |
| Reporting | 80 | Failures and held jobs are visible |
| Coverage of the 100-employer pilot | 25 | 23 configured, 20 readable, 10 with whole boards |
| Resume matching | 0 | Not built, by design |

## Why not higher

- All live evidence comes from one calendar day.
- No real new, changed or removed job has been observed yet.
- There is no scheduler, alert or automatic backup.

## Before an unattended pilot

Five consecutive daily runs that meet the criteria in REMAINING_TASKS.md.
