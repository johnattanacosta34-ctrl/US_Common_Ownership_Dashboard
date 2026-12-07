# Processing Log: 13F Holdings, Market Value and Concentration Metrics

## 1. Purpose

This log records the data cleaning, scope and calculation decisions for the project *US Institutional Common Ownership & Market Concentration Dashboard*. It documents how 13F holdings were prepared for 26 quarters (2020 Q1 to 2026 Q2), how market value and market capitalization were made comparable, and how the Herfindahl-Hirschman Index (HHI) was computed for the selected sectors.

Local data are stored in `<DATA_DIR>/` (raw SEC files) and in `data/processed/` (generated files, excluded from version control).

## 2. Scope

**Period:** 26 complete quarters, from 2020 Q1 to 2026 Q2.

**Sectors:** technology and commercial banks, defined by SIC codes (four digits) from the SEC submissions endpoint.

| Sector | SIC4 | Notes |
|---|---|---|
| Electronic computers | 3571 | Included as a documented exception. It contains Apple, the largest firm in the group, but has only 7 companies in the sample. |
| Semiconductors | 3674 | |
| Prepackaged software | 7372 | |
| Computer programming and data services | 7370 | |
| National commercial banks | 6021 | |

**Excluded by definition:** investment banks and brokers (SIC 6211, e.g. Goldman Sachs, Morgan Stanley, Charles Schwab), ETFs and funds, American Depositary Receipts (ADR), REITs, energy and other industries.

**Universe:** 71,516 distinct CUSIP appear in the 26 quarterly position files. 389 CUSIP are in scope after mapping.

## 3. Source files

Each quarter folder in `<DATA_DIR>/` contains:

- `INFOTABLE.tsv`: holdings, one row per position and manager.
- `SUBMISSION.tsv`: accession number, filing date, form type and report period.
- `COVERPAGE.tsv`: manager name and amendment information.

Rows are joined on `ACCESSION_NUMBER`. In every quarter processed there were 0 rows without a submission match and 0 rows without a cover match.

## 4. Filters on holdings

- Only common shares (`SSHPRNAMTTYPE = SH`). Bonds (`PRN`) are excluded.
- Only rows with an empty `PUTCALL`. Options (`Put`, `Call`) are excluded.

## 5. Amended filings

Amendments are identified with `AMENDMENTTYPE` in `COVERPAGE.tsv`. Reference quarter: 2023 Q1.

| Value | Coverpage records | Treatment |
|---|---|---|
| Empty or `N` | 8,761 | Original filing, no amendment |
| `Y RESTATEMENT` | 357 | Replaces the original. Only the latest filing is kept. |
| `Y NEW HOLDINGS` | 83 | Adds positions. Combined with the original (see below). |

Form types in 2023 Q1: `13F-HR` (7,090), `13F-HR/A` (432), `13F-NT` (1,668) and `13F-NT/A` (11). The 13F-NT filings contain 0 holding rows, so they add no positions and are not excluded.

Rules applied for each manager (`CIK`) and report period (`PERIODOFREPORT`):

- **Restatement or no amendment:** only the most recent filing is kept.
- **New holdings:** for each CUSIP, the most recent filing that reports it is kept. Positions that appear only in the original filing are also kept.

Effect in 2023 Q1: positions went from 1,847,520 (latest filing only) to 1,877,424 (new holdings combined). 29,904 positions that would otherwise be lost are kept.

## 6. Market value unit

The SEC readme (`FORM13F_readme.htm`) states that starting on January 3, 2023, market value is reported in whole dollars. Before that date it was reported in thousands of dollars. The readme does not say whether the date refers to the filing date or the report period.

**Finding:** the filing date rule alone is not sufficient. In 2023 Q1 every filing is dated after January 3, 2023, yet about 480,000 rows are still reported in thousands.

Example: filing 0000046392-23-000002 was filed on 25-JAN-2023 and reports Apple (CUSIP 037833100) with a `VALUE` of 8,057 for 62,013 shares. That is 0.13 per share, which is not a plausible Apple price. Multiplying `VALUE` by 1,000 gives 129.93 per share, consistent with the other managers in the same quarter.

## 7. Correction method

Two steps, applied in order:

1. **Filing date rule.** Rows with `FILING_DATE` before 2023-01-03 are multiplied by 1,000.
2. **Price check rule.** The implied price per share (`VALUE_USD / SSHPRNAMT`) is compared with the median implied price of the same CUSIP in the same quarter. Rows whose price is between 0.0005 and 0.002 times the median are multiplied by 1,000.

Rows whose price ratio to the median is between 0.002 and 0.5, above 2, exactly 0, or undefined are flagged as needing review. They are kept as reported and are not corrected or excluded.

Results by period:

- 2020 Q1: rule 1 corrects 1,930,248 rows, rule 2 corrects 142 more.
- 2023 Q1: rule 1 corrects 0 rows, rule 2 corrects 481,867 rows.

### Validation with Apple

The median implied price of Apple is between 115.81 and 364.80 USD in all 26 quarters, which is consistent with Apple's price history in the period. These are medians of the implied prices in the data, not official closing prices. Examples used as checks:

- JPMorgan (CIK 0000019617) has the most corrected rows in 2023 Q1. Its Apple position is 128,268,377 shares and 16,665,911,000 USD, which gives 129.93 USD per share. Adams Diversified Equity Fund reports 954,500 shares and 124,018,185 USD, also 129.9 USD per share. The share counts are of the same order of magnitude, so the error was in `VALUE`, not in `SSHPRNAMT`.

## 8. Known open points in the unit correction

- 2022 Q3 has 3,831 step-2 corrections (about 0.16 % of rows) and 2022 Q4 has 1,040. The top five managers in 2022 Q3 account for about 17 % of them. It is not yet known whether these are scale errors in `VALUE` or inflated share counts in `SSHPRNAMT`. The impact on aggregate results is small. Status: resolved in `05b_fix_units_and_shares.py` (see section 13, point 7).
- Rows flagged for review range from about 31,000 to 146,000 per quarter. They are kept as reported. Status: they are not used to correct values; the HHI calculation does not depend on them.

## 9. Positions dataset

For each quarter the script writes `positions_<quarter>.csv`, with one row per manager (`CIK`), period (`PERIODOFREPORT`) and security (`CUSIP`). Columns: `SSHPRNAMT` (sum of shares) and `VALUE_USD` (sum of corrected values).

Share and value totals are the sum of the rows after the rules above. They are not an official SEC total.

## 10. Sector classification

### 10.1 Mapping chain

1. **CUSIP to ticker:** OpenFIGI, using the API key stored in `.env`. The US listing is selected by exchange code (`US`, `UN`, `UA`, `UP`, `UW`) and security type `CommonStock` (OpenFIGI returns both `Common Stock` and `CommonStock`). Verified with JPMorgan (listed on `UN`) and Oracle (listed on `US`, `UN`, `UA`, `UP`).
2. **Ticker to CIK:** the SEC file `company_tickers.json`, read in memory.
3. **CIK to SIC:** the SEC submissions endpoint (`data.sec.gov/submissions/`). This is the code currently registered by the company.

Result of the mapping of 71,516 CUSIP: 6,051 mapped to a US ticker; 65,465 without a US listing (ETFs, ADRs, REITs, energy, bonds and other industries); 1,967 with a ticker not found in the SEC file. 389 CUSIP are in scope.

Verified examples: Apple (AAPL, SIC 3571), Microsoft (MSFT, 7372), Oracle (ORCL, 7372), JPMorgan (JPM, 6021), Bank of America (BAC, 6021), Citigroup (C, 6021), Wells Fargo (WFC, 6021), Alphabet (GOOG and GOOGL, CIK 0001652044, 7370). Goldman Sachs (GS), Morgan Stanley (MS) and Schwab (SCHW) have SIC 6211 and are out of scope.

### 10.2 Scope check

- 3571: seven companies (AAPL, DELL, OMCL, OSS, SCKT, SMCI, XNDU). Six are computer or hardware companies. OMCL and XNDU are documented as weak matches and are kept, because their weight in value is small.
- 6021: 85 companies, including the major commercial banks listed above.
- The SIC code is the current one in the SEC, not the one applicable in each year. This is a limitation.

### 10.3 Share of 13F value in scope

Share of total 13F value held in the in-scope CUSIP, by quarter, ranges from 17.5 % (2020 Q1) to 28.6 % (2026 Q1). This is a coverage control, not a concentration measure.

## 11. Market capitalization

### 11.1 Prices

Source: Yahoo Finance through the `yfinance` library. This is not an official source.

- `auto_adjust=False` is used to avoid dividend adjustment.
- Yahoo adjusts prices for stock splits even with `auto_adjust=False`. The split factor is applied to obtain nominal prices for each quarter end. Example: Apple's close on 31 March 2020 is 63.57 in split-adjusted terms and 254.29 nominal (factor 4). The 254.29 matches the median implied price of Apple in the 13F data for that quarter.
- Price of the last trading day on or before each quarter end. Example: 30 December 2022 for Apple (129.93), since 31 December 2022 was a Saturday.
- One company (NXDR) has no price and is excluded.

### 11.2 Shares outstanding

Source: SEC XBRL company concepts.

- Primary: `us-gaap:CommonStockSharesOutstanding` (balance sheet, total across share classes), matched to the quarter end within 45 days.
- Fallback: `dei:EntityCommonStockSharesOutstanding` (cover page), first value on or after the quarter end, within 120 days.

Some companies report `dei` only per share class and return an error for the total. Alphabet is one of these; its total is taken from the balance sheet concept.

### 11.3 Split basis (correction applied)

Share counts reported in a filing are in the split basis of the filing date. Prices are in the nominal basis of the quarter. Without correction, the market capitalization of a company can be off by a factor of the split ratio.

The correction multiplies each reported share count by the product of the splits that occurred after its filing date (`FILED`). Market capitalization is then computed with the split-adjusted price (`CLOSE_SPLIT_ADJ`), so shares and price are in the same basis.

Before this correction, NVDA in 2023 Q4 had a market capitalization of about 12.2 trillion USD. After the correction, it is about 1.22 trillion USD, consistent with its market value at that time.

### 11.4 Coverage

- Companies with share data: 328 of 389 in-scope tickers (CIK).
- Companies without share data, excluded and documented: 59. They are mainly multi-class software and internet companies, and companies that are not in the XBRL data for the relevant concept. Their weight in value is reported separately (about 4.4 % of total 13F value across the 26 quarters, and a larger share within the in-scope value).
- Quarter rows with market capitalization: 7,056.
- Source of shares per row: balance sheet 5,767; cover page 1,289; none 713. Rows with `none` are excluded from the HHI of that quarter, not filled.

## 12. Herfindahl-Hirschman Index

### 12.1 Definition used

- Unit of analysis: the company (CIK). Each CIK appears once per quarter, so classes of the same company are not counted twice. The ticker shown is the first one found for that CIK.
- Market share of each company within its SIC4 in a quarter: market capitalization divided by the sum of the market capitalizations of all companies in the same SIC4 and quarter, in percent.
- HHI = sum of squared market shares, on a scale from 0 to 10,000.

### 12.2 Results (latest run, 2020 Q1 to 2026 Q2)

| SIC4 | Sector | Mean HHI | Min | Max |
|---|---|---|---|---|
| 3571 | Electronic computers | 9,451 | 8,765 | 9,722 |
| 7370 | Computer programming and data services | 8,841 | 7,980 | 9,605 |
| 7372 | Prepackaged software | 3,515 | 2,785 | 4,032 |
| 3674 | Semiconductors | 2,311 | 1,100 | 4,110 |
| 6021 | National commercial banks | 1,803 | 1,469 | 2,215 |

Interpretation:

- 3571 and 7370 are dominated by one company (Apple and Alphabet respectively), so their HHI is close to the maximum.
- 7372 has about 120 companies and moderate concentration.
- 6021 has the lowest concentration, as expected for a sector with many banks of similar size.

### 12.3 Semiconductors, 2026 Q2

Market capitalization of the semiconductor sector rises about 50 % between 2026 Q1 (7.66 trillion USD) and 2026 Q2 (11.45 trillion USD). A check of the firm-level data shows:

- No company appears in 2026 Q2 only, so the rise is not caused by coverage changes.
- The increase is spread across several companies: MU (+922 bn USD), AMD (+617 bn), NVDA (+602 bn), INTC (+483 bn), AVGO (+331 bn), AMAT (+302 bn).
- Daily prices from 23 June to 9 July 2026 for MU, AMD, INTC and NVDA show gradual changes and no isolated spikes on 30 June. The 30 June closes are part of the trend.
- Source of the prices: Yahoo Finance only. An independent check of these closes has not been performed. Status: pending, optional.

This movement is treated as a market result in the data. The HHI of semiconductors in 2026 Q2 is sensitive to it and should be cited as such.

## 13. Limitations

1. The SIC code is the current one in the SEC, not the one applicable in each year.
2. Prices come from Yahoo Finance, which is not an official source. Splits are applied from the same source.
3. Multi-class companies: shares are the total across classes (balance sheet concept), but the price is that of one ticker per company.
4. 59 companies are excluded for lack of share data. Their weight is reported, and they can bias the HHI of software and internet subsectors downward.
5. The HHI depends on the coverage of the mapping. Companies that are not mapped (65,465 CUSIP without US listing, mostly non-US companies, funds and ADRs) are outside the analysis by design.
6. The share of 13F value in scope (17.5 % to 28.6 %) shows that most institutional value is outside technology and banks. The HHI measures competition among companies in each sector, not the holdings of institutions.
7. Resolved in `05b_fix_units_and_shares.py`: filings that already reported VALUE in dollars before 2023 are detected at filing level (implied price about 1,000x the market price) and rescaled as a whole (664 filings); remaining outliers outside 0.5-2x the market price (1.1% of rows) are dropped.

## 14. Status

| Item | Status |
|---|---|
| Scope (technology and banks, 2020Q1-2025Q4) | Done |
| Holdings cleaning and amendments (NEW HOLDINGS summed, see 03c) | Done |
| Unit correction (date rule + filing-level check in 05b) | Done |
| Sector mapping (OpenFIGI, SEC) | Done |
| Market capitalization with split basis | Done |
| HHI by SIC4 and quarter | Done |
| MHHI and MHHI Delta | Done |
| Competitor network (NetworkX) | Done |
| Supabase tables, RLS and views | Done |
| Tableau Public dashboard (three pages) | Done |
| Verification of prices with an independent source | Optional |
| Removal of temporary files and audit script | Done |

## 15. Tools

Python 3.13 with pandas, numpy, requests, yfinance and python-dotenv for processing; Git and GitHub for version control; OpenFIGI and SEC EDGAR as data sources. AI assistance was used to debug the code and to draft this document. All decisions were checked against the source files and the outputs of each run.