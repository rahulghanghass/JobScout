# Remaining tasks

## 1. Daily runs

Run once a day from the JobScout folder, with a new ID each day:

    .\JobScout.cmd collect --run-id day02 --boards

If a run is interrupted, repeat the same command with the same ID. Then open `runs\live\results.xlsx`.

A day passes when:

- The command succeeds, or the Failures sheet explains every failed employer.
- The job counts in the Collections sheet match the counts shown on the portals.
- Three jobs from the Change log sheet match the live portal: one new, one modified and one removed, where present.
- No job is shown as removed while it is still open on the portal.
- Every row in the Strict 24h sheet has a Greenhouse publication time inside the window.

After five such days, reassess readiness. Do not fill gaps with simulated data.

## 2. Decisions needed

- **Warehouse jobs (JS-19).** May a reviewed list of Flexport warehouse names count as US evidence?
- **Boards under review (13, 30, 68 and 89).** Do these sites belong to the pilot employers, and are the jobs in the US? Until that is settled, 3,478 jobs stay out of the US sheet.
- **Oracle posting time.** Oracle supplies an exact posted start time. May it count as first publication? That meaning is not confirmed, so it does not count today.

## 3. Development, in order

1. Board readers for the ten portals that have only one known page.
2. Configurations for the other 77 pilot employers.
3. A daily schedule with an alert on failure and a backup of `runs\live`.
4. A newer sqlx release for the SQLite advisory (JS-20).
5. One stored copy of each description.
6. Resume matching, after the daily runs have passed.
