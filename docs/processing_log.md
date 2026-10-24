# Processing Log: INFOTABLE Unit Correction and Aggregation

## Purpose
This log records the data cleaning decisions for the 13F quarterly files in `<DATA_DIR>/`. It documents how the. It documents how the market value field (`VALUE`) was made comparable across 2020 Q1 to 2026 Q2.

## Source files

Each quarter folder contains `INFOTABLE.tsv` (holdings), `SUBMISSION.tsv` (filing date and period) and `COVERPAGE.tsv` (manager name and amendment information). Rows are joined on `ACCESSION_NUMBER`. All rows matched: 0 rows without a submission match and 0 rows without a cover match in every quarter tested.

## Filters applied
- Only common shares (`SSHPRNAMTTYPE = SH`). Bonds (`PRN`) are excluded.
- Only rows with an empty `PUTCALL`. Options (`Put`, `Call`) are excluded.

## Problem found: the unit of VALUE

The SEC readme (`FORM13F_readme.htm`) states that starting on January 3, 2023, market value is reported in whole dollars. Before that date, it was reported in thousands. The readme does not say whether the date refers to the filing date or the report period.

## Method
1. **Filing date rule.** Rows with `FILING_DATE` before 2023-01-03 are multiplied by 1,000.
2. **Price check rule.** The implied price per share (`VALUE_USD / SSHPRNAMT`) is compared with the median price of the same CUSIP in the same quarter. Rows whose price is between 0.0005 and 0.002 times the median are multiplied by 1,000 again.
3. **Review flag.** Rows whose ratio to the median is between 0.002 and 0.5, above 2, exactly 0, or undefined are flagged for review and kept as reported.

## Why the filing date alone is not enough

In 2023 Q1 every filing is dated after 2023-01-03, so rule 1 corrects no rows. However, rule 2 corrects 481,672 rows. Apple's implied price in these rows is about 1,000 times lower than the median, which means they are still in thousands.Example: filing 0000046392-23-000002 was filed on 25-JAN-2023 and reports Apple with a total of 8,057 (thousands) for 62,013 shares, which gives 0.13 per share before correction and 129.93 after correction.

## Validation: Apple median implied price (USD)
| Quarter | Median price | Step 2 rows corrected |
|---|---|---|
| 2020 Q1 | 293.65 | 142 |
| 2020 Q2 | 254.29 | 178 |
| 2020 Q3 | 364.80 | 145 |
| 2020 Q4 | 115.81 | 298 |
| 2021 Q1 | 132.69 | 227 |
| 2021 Q2 | 122.15 | 172 |
| 2021 Q3 | 136.96 | 125 |
| 2021 Q4 | 141.50 | 165 |
| 2022 Q1 | 177.57 | 285 |
| 2022 Q2 | 174.61 | 299 |
| 2022 Q3 | 136.72 | 3,832 |
| 2022 Q4 | 138.20 | 1,000 |
| 2023 Q1 | 129.93 | 481,672 |
| 2023 Q2 | 164.90 | 324,737 |
| 2023 Q3 | 193.97 | 273,264 |
| 2023 Q4 | 171.21 | 240,099 |
| 2024 Q1 | 192.53 | 256,874 |
| 2024 Q2 | 171.48 | 238,031 |
| 2024 Q3 | 210.62 | 232,897 |
| 2024 Q4 | 233.00 | 214,389 |
| 2025 Q1 | 250.42 | 196,018 |
| 2025 Q2 | 222.13 | 194,860 |
| 2025 Q3 | 205.17 | 198,264 |
| 2025 Q4 | 254.63 | 164,649 |
| 2026 Q1 | 271.86 | 166,098 |
| 2026 Q2 | 253.79 | 148,278 |

All 26 medians fall between 115 and 365 USD.

## Check on a manager with many corrected rows

JPMorgan Chase (CIK 0000019617) has the most corrected rows in 2023 Q1. Its Apple position in `positions_2023_Q1.csv` is 128,268,377 shares and 16,665,911,000 USD, which gives 129.93 USD per share. Other managers in the same quarter, such as Adams Diversified Equity Fund (954,500 shares, 124,018,185 USD), give the same implied price. The share counts are of the same order of magnitude, so the error was in `VALUE`, not in `SSHPRNAMT`.

## Open items
- **Amendments.** The script keeps only the latest filing per manager and period. This was not yet verified against `AMENDMENTTYPE` in `COVERPAGE.tsv`. [Write the result here after running the check.]
- **Rows for review.** Between 30,000 and 144,000