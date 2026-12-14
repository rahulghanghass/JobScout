# Platform coverage

Observed live on 13 December 2026. "Complete" means the number of unique jobs equals a total stated by the portal or its sitemap.

## Whole boards

| ID | Employer | Platform | Jobs | US sheet | Descriptions | Date evidence |
|---:|---|---|---:|---:|---:|---|
| 80 | Flexport | Greenhouse | 227 of 227 | 103 | 227 | First publication time |
| 63 | DataLab USA | Lever | 14, no total stated | 14 | 14 | None |
| 18 | College of William and Mary | Workday | 95 of 95 | 95 | 95 | Start date |
| 8 | Tulane | Oracle | 187 of 187 | 187 | 187 | Posted start time |
| 31 | University of St. Thomas | iCIMS | 21 of 21 | 21 | 21 | Date only |
| 61 | Springs Window Fashions | iCIMS | 22 of 22 | 18 | 22 | Date only |

## Whole boards under review

These are complete, but the employer match or US location is not settled. Descriptions and dates are not read, and no job enters the US sheet.

| ID | Employer | Platform | Jobs |
|---:|---|---|---:|
| 13 | Global GP | Workday | 1,832 of 1,832 |
| 30 | Detroit Diesel | Workday | 62 of 62 |
| 68 | Meritor (Cummins site) | Oracle | 1,039 of 1,039 |
| 89 | Siemens Healthcare Diagnostics | Workday | 545 of 545 |

## One known page only

2 DRiV board, 14 Cornerstone, 26 BambooHR, 27 GovernmentJobs / NEOGOV, 34 Zurich group board, 38 PageUp, 67 UKG Pro, 74 Dayforce, 81 Taleo, 82 Avature.

## Refused, not bypassed

| ID | Employer | Reason |
|---:|---|---|
| 25 | Oticon (custom iCIMS site) | The job page refused or redirected the request |
| 66 | Missouri State University | robots.txt disallows automated reading |
| 85 | CBRE | The robots.txt request was answered with a challenge |

## No live coverage

SmartRecruiters has an earlier Python parser but no configured employer. SAP SuccessFactors has no adapter. The other 77 pilot employers have no configuration yet.

## Field limits

- **Dates.** Workday, Oracle and iCIMS dates are stored as labels. iCIMS gives midnight Eastern time for a job its own page shows as posted at 2:41 PM. None of the three is confirmed as first publication, so these jobs never enter the strict list.
- **Greenhouse.** `first_published` appears as a separate field in the official documentation, but the documentation does not explain what happens when a job is unpublished and published again. In the captured data it is never later than `updated_at`.
- **Requisition.** Employer 31 shows a position number, not a requisition number, so none is stored. Lever supplies none.
- **Application links.** Lever and iCIMS supply one. For Workday and Oracle the job page is stored, because no separate link was verified.
- **US filter.** Workday states only the primary country in a structured field. A foreign job with a second US site would be missed.
- **Qualifications.** Minimum and preferred qualifications, education, clearance and sponsorship statements stay inside the original description text. They are not separate fields.
- **Permission.** robots.txt was checked for every board. The terms of use of each site were not reviewed.
