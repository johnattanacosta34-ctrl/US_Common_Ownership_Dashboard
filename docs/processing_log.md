# Processing Log: INFOTABLE Unit Correction and Aggregation

## Purpose

This log records the data cleaning decisions for the 13F quarterly files stored in `<DATA_DIR>/`. It documents how the market value field (`VALUE`) was made comparable across 2020 Q1 to 2026 Q2.

## Source files

Each quarter folder contains three files:

- `INFOTABLE.tsv`: holdings, one row per position.
- `SUBMISSION.tsv`: filing date and report period.
- `COVERPAGE.tsv`: manager name and amendment information.

Rows are joined on `ACCESSION_NUMBER`. In every quarter tested, there were 0 rows without a submission match and 0 rows without a cover match.

## Filters applied

- Only common shares (`SSHPRNAMTTYPE = SH`). Bonds (`PRN`) are excluded.
- Only rows with an empty `PUTCALL`. Options (`Put`, `Call`) are excluded.
- For each manager (`CIK`) and report period (`PERIODOFREPORT`), only the most recent filing is kept, based on `FILING_DATE`.

## Problem found: the unit of VALUE

The SEC readme (`FORM13F_readme.htm`) states that starting on January 3, 2023, market value is reported in whole dollars. Before that date, it was reported in thousands of dollars. The readme does not say whether the date refers to the filing date or the report period.

## Method

The script applies two correction steps, in this order.

1. **Filing date rule.** Rows with `FILING_DATE` before 2023-01-03 are multiplied by 1,000.
2. **Price check rule.** The implied price per share (`VALUE_USD / SSHPRNAMT`) is compared with the median implied price of the same CUSIP in the same quarter. Rows whose price is between 0.0005 and 0.002 times the median are multiplied by 1,000.
3. **Review flag.** After both steps, rows whose ratio to the median is between 0.002 and 0.5, above 2, exactly 0, or undefined are flagged for review. They are kept as reported and are not corrected.

## Why the filing date alone is not enough

In 2023 Q1, every filing is dated after 2023-01-03, so rule 1 corrects no rows. However, rule 2 corrects 481,672 rows.

Example: filing 0000046392-23-000002 was filed on 25-JAN-2023 and reports Apple (CUSIP 037833100) with a total `VALUE` of 8,057 for 62,013 shares. That is 0.13 per share, which is not a plausible Apple price. Multiplying `VALUE` by 1,000 gives 129.93 per share, which is consistent with the other managers in the same quarter.

In 2020 Q1, the situation is the reverse: rule 1 corrects 1,917,197 rows, and rule 2 corrects 142 more rows.

## Validation: Apple median implied price (USD)

The table shows the median implied price of Apple after both steps, and the number of rows corrected by step 2.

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

All 26 medians fall between 115 and 365 USD. These are medians of the implied prices in the data, not official closing prices. They have not yet been checked against an external price source.

## Check on a manager with many corrected rows

JPMorgan Chase (CIK 0000019617) has the most corrected rows in 2023 Q1, with 23,952 rows corrected in step 2. Its Apple position in `positions_2023_Q1.csv` is 128,268,377 shares and 16,665,911,000 USD, which gives 129.93 USD per share.

Other managers in the same quarter give the same implied price. For example, Adams Diversified Equity Fund reports 954,500 shares and 124,018,185 USD, which also gives 129.9 USD per share. The share counts are of the same order of magnitude, so the error was in `VALUE`, not in `SSHPRNAMT`.

Step 2 corrected rows for 1,259 different managers in 2023 Q1, so the correction is not limited to a few managers.

## Open items

- **Amendments.** The script keeps only the latest filing per manager and period. This has not yet been verified against `AMENDMENTTYPE` in `COVERPAGE.tsv`. Status: not yet verified. Planned check: count combinations of `ISAMENDMENT` and `AMENDMENTTYPE` for 2023 Q1, and check whether any amendment only adds positions instead of replacing the original filing.
- **Rows flagged for review.** Between 31,126 and 144,122 rows per quarter are flagged. They are kept as reported and are not corrected or excluded. Decision: pending. Status: to be decided before the HHI calculation.
- **Unusual quarters.** 2022 Q3 (3,832 corrections) and 2022 Q4 (1,000 corrections) have much higher counts than the neighboring quarters. The cause has not been investigated. Status: pending.
- **External price check.** The Apple medians have not been compared with official closing prices. Status: pending.

## Tools used

Python 3.13 with pandas and numpy for processing, and Git and GitHub for version control. AI assistance was used to debug the code. All decisions were checked against the source files in each quarter folder.