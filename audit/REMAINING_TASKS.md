# Remaining tasks

## 1. Five-day validation

Two versions run side by side. Each has its own folder and database.

| | Audited version | Current version |
|---|---|---|
| Folder | `C:\Users\rahul\JobScout-validation` (tag `audit-complete-20261213`) | the JobScout folder |
| Command, day 1 | `.\JobScout.cmd collect --run-id val-day01 --boards` | `.\JobScout.cmd collect --run-id cal-day01 --boards --folder daily --resume C:\path\resume.md` |
| Employers | 10 whole boards | All employers with a supported board |
| What it proves | Stable daily collection, change tracking and the strict 24-hour rule | The calendar window, identifiers, partial lists and the personal shortlist |

Day 1 of the audited version ran on 14 December 2026, 12:01 AM to 12:13 AM New York time: 10 of 10 boards, 4,029 jobs, 438 in the US sheet. Continue with `val-day02`. Day 1 of the current version has not run yet.

In the same PowerShell window, set `$env:SCOUT_MAX_DETAILS = "50"` before the command for the current version. One run then takes about three hours. With the default of 200 descriptions per employer the first runs can take more than six hours, because all Workday employers share one request every five seconds. Keep the same value for all five days.

Use a new run ID each day: `val-day02`, `cal-day02` and so on. Run the two commands one after the other, not at the same time, because both read Workday. The current version refuses to start while another copy of itself reads the portals. The audited version is older and does not know this lock. After an interruption, repeat the same command with the same ID. Do not change code, employers or settings during the five days. Pause development runs on the same portals.

A day passes when:

- The command succeeds, or the Failures sheet explains every failed employer.
- Job counts in the Collections sheet match the portals for five employers checked by hand.
- Three jobs from the Change log match the live portal: one new, one changed and one removed, where present.
- No job is shown as removed while it is still open.
- Audited version: every row in Strict 24h has a Greenhouse publication time inside the 24 hours.
- Current version: every row in Recent Postings has date evidence of class 1, 2 or 3 between 12:00 AM New York time of the previous day and the scan. Check five rows against the portal.
- Current version: no job appears in Newly discovered on two days, and no job in two Shortlist files.
- Current version: the mandatory requirements of every job in the Shortlist file were compared with the posting by hand.
- Current version: no job appears twice, and no job without an official number changes its JobScout ID.

The window rules are judged separately. A job can be correct in the calendar list and absent from the strict list.

Record failures as they are. Do not fill a gap with simulated data. A missed day means one more day at the end.

## 2. Decisions needed

- **Jobs without a posting date.** SuccessFactors boards (2, 4, 34 and 58) and Unifi (0) give no usable date. A qualified job from them appears in the Matching sheet and never in the dated shortlist. Decide whether a newly observed one should be delivered, marked as "date not proven".
- **Older qualified jobs.** A job published before the window that was never delivered stays in the Matching sheet only.
- **Partial boards.** Closed jobs on partial lists stay listed. Decide whether they should expire after some days without being seen.

## 3. Development, in order

1. Permission or an official feed for employers with restricted access.
2. Readers for Dayforce, Cornerstone, NEOGOV and Taleo Business Edition, if the site rules allow it.
3. A daily schedule with an alert on failure and a backup of the database.
4. A newer Python, which closes the SQLite advisory for Python too.
5. A check of 50 rejected and 50 below-minimum jobs by the owner of the resume, to find rules that are too strict. Only then change `matching.json`.
