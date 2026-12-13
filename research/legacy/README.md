# Daily retrieval pilot | 13 December 2026

Python 3.11+. Read-only. No matching, application submission or scheduler. Extract the archive and keep its files together. Excel row numbers refer to Pilot 100 in the supplied workbook as delivered, before sorting. boards.json is a fixed allowlist of 60 verified boards plus two partially verified feeds. The 38 other rows remain untested in this phase.

## Reproduce the offline checks

    python test_pilot.py

The tests cover exact boundary behavior, time offsets, missing dates, updates, duplicate requisitions, selected feed fields, and 56 observed detail URLs on 15 platform families. Workday (20), ADP (2) and Oracle previews (4) use reconstructed field fragments for parser checks. These are regression inputs, not full page archives. samples.json is keyed by Excel row minus two. Each entry contains a short title, location, ID, date label, detail URL, Apply destination or route, and note. Titles and locations can be abbreviated. URLs are historical evidence and can expire.

A separate Python pass used extracted page text from twelve web reader results. ID candidates matched ten observed values, including three PageUp jobs and three iCIMS records, one of which returned only a position number. The enFocus and Choctaw identifiers came from URLs and were missed by the text parser. Text inputs are not redistributed. Browser checks supplied the definitive sample observations. Indexed and live pages may differ, particularly MaineHealth requisition 97110.

## Feed reads

    python pilot.py 82 --live --end 2026-12-13T15:00:00Z
    python pilot.py 65 --live
    python pilot.py 95 --live
    python pilot.py 97 --live
    python pilot.py 82 --file greenhouse.json

Omit --end for current UTC. Historical end times do not restore historical feed contents. One unauthenticated request per call, 25 MB cap, no redirect following or retries. Check access terms before use. Stop on denials, challenges or rate limits. No task here polls a feed. Constrain future schedules per host. Check total_reported against count, recheck missing pages and reconcile closed jobs before any use. The script does not paginate, persist history or attest that an application is open.

- Flexport, row 82. Greenhouse first_published only. title, company_name, content and absolute_url come from the job board response. absolute_url is a detail URL, check the embedded form. The explicit US screen uses United States or U.S. Remote in the location. Ambiguous, multi-location and unlabelled US sites need review. Preserve tenant and posting ID. Check missing or shared requisitions separately.
- DataLab USA, row 65. Lever country US, descriptionPlain plus list and additional sections, applyUrl and posting UUID. Some content is HTML. createdAt cannot qualify a posting. Employer from board context.
- Asta CRS and Rootshell, rows 95 and 97. SmartRecruiters list or detail JSON accepted. An empty list is inconclusive. The historical detail flag active does not prove freshness. releasedDate is preserved separately. The code does not follow ref links automatically.
- Exact period is (end minus 24 elapsed hours, end] in UTC. Unknown or future timestamps return null. Never interpret a timestamp test as approval to send an alert. Only Greenhouse supplied an explicit first publication signal. This pilot contains one verified Greenhouse board and one verified Lever board, so no second tenant was available for either.

## Portal checks

    python pilot.py 7 --file snapshot.json
    python pilot.py 7 --file detail.html
    python pilot.py 7 --browser
    python pilot.py 7 --browser --title "Exact title copied from the visible search result"

For saved snapshots provide JSON with text containing one rendered detail, optional heading and url, and links as pairs of visible label and absolute URL. For saved HTML the script returns unverified JobPosting structured data and hrefs. Treat raw content as untrusted data. Dates in raw markup are not automatically promoted to original dates.

Optional --browser requires playwright and its Chromium browser. Use only with permission for automation. It reads a single public results page or an exact job title on that page. No attempts to bypass gates. Browser mode is experimental. Some portals rely on frames, scripts, consent, inaccessible links, filters, repeated titles or navigation controls. Title lookup may fail. Selectors can return partial data, related vacancies or generic links. Review raw_detail, links and the board identity. Browser results never set a positive 24-hour flag. A failed or empty capture is not evidence of no vacancies. There is no generic scraper for gated JobDiva or empty Rippling.

Workday shows relative ages and facility codes. Oracle previews have unzoned times. Taleo can include zone parameters without proving an original publication event. iCIMS templates may require frames or login destinations. PageUp frequently shows deadlines. ADP uses separate job and requisition IDs. Custom branded sites can use different application systems. Refer to Platform tests and Retrieval tests for exceptions.

## Evidence and limits

Browser requests succeeded for the four JSON endpoints. Python live network failed locally at DNS resolution. Python transport, optional Playwright mode and unattended multi-day reliability have not passed live testing. Never treat the offline tests as a live collector certification. Assess daily repeatability, timestamp semantics, pagination, US coverage, identity, ID reuse, description completeness, link validity and freshness before deployment. Do not store application data or visit forms automatically.