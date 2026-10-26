# Processing Log: INFOTABLE Unit Correction, Amendments and Sector Scope

## Purpose

This log records the data cleaning and classification decisions for the 13F quarterly files stored in `<DATA_DIR>/`. It documents how the market value field (`VALUE`) was made comparable across 2020 Q1 to 2026 Q2, how amended filings were handled, and how companies will be assigned to sectors for the concentration analysis.

## Source files

Each quarter folder contains three files:

- `INFOTABLE.tsv`: holdings, one row per position.
- `SUBMISSION.tsv`: filing date and report period.
- `COVERPAGE.tsv`: manager name and amendment information.

Rows are joined on `ACCESSION_NUMBER`. In every quarter processed, there were 0 rows without a submission match and 0 rows without a cover match.

## Filters applied

- Only common shares (`SSHPRNAMTTYPE = SH`). Bonds (`PRN`) are excluded.
- Only rows with an empty `PUTCALL`. Options (`Put`, `Call`) are excluded.

## Handling of amended filings

Amendments are identified with `AMENDMENTTYPE` in `COVERPAGE.tsv`. Reference quarter: 2023 Q1.

| Value | Coverpage records | Treatment |
|---|---|---|
| (empty) or `N` | 8,761 | Original filing, no amendment. Counted before keeping one filing per manager. |
| `Y RESTATEMENT` | 357 | Replaces the original. Only the latest filing is kept. |
| `Y NEW HOLDINGS` | 83 | Adds positions. Combined with the original (see below). |

Form types in `SUBMISSION.tsv` for 2023 Q1: `13F-HR` (7,090), `13F-HR/A` (432), `13F-NT` (1,668) and `13F-NT/A` (11). The 13F-NT filings contain 0 holding rows in `INFOTABLE.tsv`, so they add no positions and are not excluded.

Rules applied to each manager (`CIK`) and report period (`PERIODOFREPORT`):

- **Restatement or no amendment:** only the most recent filing is kept.
- **New holdings:** for each CUSIP, the most recent filing that reports it is kept. Positions that appear only in the original filing are also kept.

Effect in 2023 Q1: positions went from 1,847,520 (latest filing only) to 1,877,424 (new holdings combined), so 29,904 positions that would otherwise be lost are kept.

## Problem found: the unit of VALUE

The SEC readme (`FORM13F_readme.htm`) states that starting on January 3, 2023, market value is reported in whole dollars. Before that date, it was reported in thousands of dollars. The readme does not say whether the date refers to the filing date or the report period.

## Method

The script applies two correction steps, in this order.

1. **Filing date rule.** Rows with `FILING_DATE` before 2023-01-03 are multiplied by 1,000.
2. **Price check rule.** The implied price per share (`VALUE_USD / SSHPRNAMT`) is compared with the median implied price of the same CUSIP in the same quarter. Rows whose price is between 0.0005 and 0.002 times the median are multiplied by 1,000.
3. **Review flag.** After both steps, rows whose ratio to the median is between 0.002 and 0.5, above 2, exactly 0, or undefined are flagged for review. They are kept as reported and are not corrected.

## Why the filing date alone is not enough

In 2023 Q1, every filing is dated after 2023-01-03, so rule 1 corrects no rows. However, rule 2 corrects 481,867 rows.

Example: filing 0000046392-23-000002 was filed on 25-JAN-2023 and reports Apple (CUSIP 037833100) with a total `VALUE` of 8,057 for 62,013 shares. That is 0.13 per share, which is not a plausible Apple price. Multiplying `VALUE` by 1,000 gives 129.93 per share, which is consistent with the other managers in the same quarter.

In 2020 Q1, the situation is the reverse: rule 1 corrects all 1,930,248 rows after keeping one filing per manager and period, and rule 2 corrects 142 more rows.

## Validation: Apple median implied price (USD)

| Quarter | Median price | Step 2 rows corrected |
|---|---|---|
| 2020 Q1 | 293.65 | 142 |
| 2020 Q2 | 254.29 | 178 |
| 2020 Q3 | 364.80 | 145 |
| 2020 Q4 | 115.81 | 298 |
| 2021 Q1 | 132.69 | 227 |
| 2021 Q2 | 122.15 | 240 |
| 2021 Q3 | 136.96 | 125 |
| 2021 Q4 | 141.50 | 168 |
| 2022 Q1 | 177.57 | 297 |
| 2022 Q2 | 174.61 | 299 |
| 2022 Q3 | 136.72 | 3,831 |
| 2022 Q4 | 138.20 | 1,040 |
| 2023 Q1 | 129.93 | 481,867 |
| 2023 Q2 | 164.90 | 324,749 |
| 2023 Q3 | 193.97 | 273,279 |
| 2023 Q4 | 171.21 | 240,108 |
| 2024 Q1 | 192.53 | 256,874 |
| 2024 Q2 | 171.48 | 239,165 |
| 2024 Q3 | 210.62 | 232,945 |
| 2024 Q4 | 233.00 | 214,398 |
| 2025 Q1 | 250.42 | 196,067 |
| 2025 Q2 | 222.13 | 194,860 |
| 2025 Q3 | 205.17 | 198,264 |
| 2025 Q4 | 254.63 | 164,655 |
| 2026 Q1 | 271.86 | 166,613 |
| 2026 Q2 | 253.79 | 150,119 |

All 26 medians fall between 115 and 365 USD. These are medians of the implied prices in the data, not official closing prices, and they have not yet been checked against an external price source.

## Check on a manager with many corrected rows

JPMorgan Chase (CIK 0000019617) has the most corrected rows in 2023 Q1. Its Apple position in `positions_2023_Q1.csv` is 128,268,377 shares and 16,665,911,000 USD, which gives 129.93 USD per share. Adams Diversified Equity Fund reports 954,500 shares and 124,018,185 USD, which also gives 129.9 USD per share. The share counts are of the same order of magnitude, so the error was in `VALUE`, not in `SSHPRNAMT`.

## Unusual quarters

2022 Q3 has 3,831 step-2 corrections (about 0.16 % of rows), and 2022 Q4 has 1,040. The top five managers in 2022 Q3 account for about 17 % of these corrections, so the cause is spread across many filers. It is not yet known whether these rows are scale errors in `VALUE` or inflated share counts in `SSHPRNAMT`. Status: pending. The impact on aggregate results is small.

## Open items

- **Rows flagged for review.** Between 31,214 and 146,305 rows per quarter are flagged and kept as reported. They are not corrected or excluded. Decision: pending, to be made before the HHI calculation. Working proposal: exclude them from HHI and report their count per quarter.
- **External price check.** The Apple medians have not been compared with official closing prices. Status: pending.
- **Unusual quarters.** See the section above. Status: pending.
- **Market value denominator for HHI.** Current `VALUE_USD` is the value held by 13F filers, not total market capitalization. Decision: pending (see below).

## Sector classification

### Scope

The sector classification applies to the CUSIPs that cover 90 % of the 2023 Q1 value. There are 23,749 distinct CUSIPs in 2023 Q1. The top 659 cover 80 % of the value, and 1,267 cover 90 %. The 1,267 CUSIPs are exported to `data/processed/top_cusips_2023_Q1.csv`.

The remaining 22,482 CUSIPs (about 10 % of the value) are marked `unclassified`. They are reported separately and excluded from the sector HHI, but their weight is shown so readers can see how much of the market is not classified.

### Discarded source

`CONSOLIDATED_OWNERSHIP_WITH_METRICS.csv` was reviewed and discarded as a sector source. It contains one SIC code (4911) and nine tickers, so it does not cover the market.

### Known issue: multiple share classes

Some issuers have more than one share class with a different CUSIP (for example, Alphabet Class A and Class C). If each class is treated as a separate company, the market share of the issuer is understated. Share classes must be grouped by issuer identifier (CIK) during mapping.

### Mapping chain (planned)

1. CUSIP to ticker, using OpenFIGI. Status: method to be confirmed.
2. Ticker to CIK, using the SEC file `company_tickers.json`.
3. CIK to SIC code, using the SEC submissions endpoint, with a User-Agent that includes a contact email.

## Denominator for the HHI (decision pending)

Two options are possible:

- **Option A: value held by 13F filers.** Uses `VALUE_USD` as is. It is available now, but it measures the holdings of 13F filers, not the size of each company, so it is only a proxy of market share.
- **Option B: total market capitalization.** Requires shares outstanding multiplied by a price. It is the standard denominator for HHI, but needs an additional data source.

Working proposal: use Option B for the final HHI, and keep Option A as a comparison. Decision: pending, to be confirmed before any HHI calculation.

## Tools used

Python 3.13 with pandas and numpy for processing, and Git and GitHub for version control. AI assistance was used to debug the code and to draft this document. All decisions were checked against the source files in each quarter folder.