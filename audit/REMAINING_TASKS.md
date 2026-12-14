# Remaining tasks

## 1. Five-day validation

Two versions run side by side. Each has its own folder and database.

| | Audited version | Current version |
|---|---|---|
| Folder | `C:\Users\rahul\JobScout-validation` (tag `audit-complete-20261213`) | `C:\Users\rahul\JobScout-calendar` (branch `validation/calendar`, no changes there) |
| Command, first day | `.\JobScout.cmd collect --run-id val-day01 --boards` | `.\JobScout.cmd collect --run-id cal-day01 --boards --folder daily --resume C:\path\resume.md` |
| Employers | 10 whole boards | All employers with a supported board |
| What it proves | Stable daily collection, change tracking and the strict 24-hour rule | The calendar window, identifiers, partial lists and the personal shortlist |

**Schedule, 14 to 18 December 2026.** Runs start at 7:30 PM New York time. On 14 December the calendar version runs alone, because the audited version has already covered that day. From 15 December both run each day: the audited version first, and the calendar version when the audited one has ended. Both finish on 18 December. Nothing starts by itself.

| Date | 1. Audited version | 2. Calendar version |
|---|---|---|
| 14 December | `val-day01` and `val-day02`, done. Both count as one calendar day. No run in the evening | `cal-day01`, alone. The first attempt of that morning does not count. Kept in `runs\daily-attempt1` |
| 15 December | `val-day03` | `cal-day02` |
| 16 December | `val-day04` | `cal-day03` |
| 17 December | `val-day05` | `cal-day04` |
| 18 December | `val-day06` | `cal-day05` |

The calendar validation starts again because the code changed: one posting that came twice had refused the Capital One board (JS-43). The folder is frozen at the head of branch `validation/calendar`, with an empty database. The first `cal-day01` is also the first live test of that correction. Look at employer 79 in the Collections and Failures sheets. Scope `partial` there means that the count still differed after a second reading.

In the same PowerShell window, set `$env:SCOUT_MAX_DETAILS = "50"` before the command for the current version. One run then takes about three hours. With the default of 200 descriptions per employer the first runs can take more than six hours, because all Workday employers share one request every five seconds. Keep the same value for all five days.

Use a new run ID each day, as in the table. Run the two commands one after the other, not at the same time, because both read Workday. The current version refuses to start while another copy of itself reads the portals. The audited version is older and does not know this lock, so nothing stops it: look before you start, and never start `val-dayNN` before `cal-dayNN` has ended, or the other way round. After an interruption, repeat the same command with the same ID. Do not change code, employers or settings during the five days. Pause development runs on the same portals.

A day passes when:

- The command succeeds, or the Failures sheet explains every failed employer.
- Job counts in the Collections sheet match the portals for five employers checked by hand.
- Three jobs from the Change log match the live portal: one new, one changed and one removed, where present.
- No job is shown as removed while it is still open.
- Audited version: every row in Strict 24h has a Greenhouse publication time inside the 24 hours.
- Current version: every row in Recent Postings has date evidence of class 1, 2 or 3 between 12:00 AM New York time of the previous day and the scan. Check five rows against the portal.
- Current version: no job appears in Newly discovered on two days, and no job delivered on two days or two Qualified_outside_window files, unless both belong to one day.
- Current version: the mandatory requirements of every job in both files were compared with the posting by hand.
- Current version: no job appears twice, and no job without an official number changes its JobScout ID.

The window rules are judged separately. A job can be correct in the calendar list and absent from the strict list.

Record failures as they are. Do not fill a gap with simulated data. A missed day means one more day at the end.

## 2. Decisions needed

- **Partial boards.** Closed jobs on partial lists stay listed. Decide whether they should expire after some days without being seen.

## 3. Development, in order

1. Permission or an official feed for employers with restricted access.
2. Readers for Dayforce, Cornerstone, NEOGOV and Taleo Business Edition, if the site rules allow it.
3. A daily schedule with an alert on failure and a backup of the database.
4. A newer Python, which closes the SQLite advisory for Python too.
5. After the validation, not during it: a warning when the same employer is stored as partial on two consecutive days.
6. A check of 50 rejected and 50 below-minimum jobs by the owner of the resume, to find rules that are too strict. Only then change `matching.json`.
