# Production readiness

**Classification: ready for a limited supervised pilot. Not ready for unattended daily use.**

The scores are judgements based on the evidence listed. They are not probabilities.

| Component | Score | Evidence and main gap |
|---|---:|---|
| Feed collection (Greenhouse, Lever) | 90 | Repeated live runs and full parity. One employer per platform. |
| Whole boards | 80 | 49 employers read without a failure in one full run. One day only. |
| Partial lists | 60 | Six employers. Their missing jobs are unknown, and closed jobs stay listed. |
| Employers without a supported board | 10 | 45 of 100. Five have one known page, and 40 cannot be read. |
| Job descriptions | 70 | At most 200 per employer and run. A large board needs many runs until every job is read. |
| Posting dates | 80 | Calendar rule tested at its limits and across clock changes. Most portals do not state a first publication. |
| Job identifiers | 85 | Tested, and stable across two live runs. |
| Locations | 70 | Workday jobs stay unknown until their description is read. |
| History and change tracking | 80 | Fixtures and two live runs on one day. No live removal observed. |
| Recovery | 90 | Killed and resumed live without loss or duplicates |
| Security | 85 | No exploitable issue found. Terms of use not reviewed. |
| Windows setup | 80 | Clean install tested on a computer that already had the tools |
| Resume matching | 0 | Not built, by design. Its input fields are prepared. |

## Why not higher

- All live evidence comes from one calendar day, a Sunday, when few jobs are published.
- There is no scheduler, alert or automatic backup.

## Before an unattended pilot

Five consecutive daily runs that meet the criteria in REMAINING_TASKS.md.
