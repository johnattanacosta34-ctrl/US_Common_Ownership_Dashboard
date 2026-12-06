# US Institutional Common Ownership & Market Concentration Dashboard

How much do the same few asset managers own of *competing* US companies, and how much does that change our view of market concentration?

This project processes six years of SEC Form 13F filings (2020–2025), computes traditional and ownership-adjusted concentration indices (HHI, MHHI, MHHI Δ) for five US technology and banking sectors, maps the network of competitors linked by shared institutional owners, and presents the results in a three-page Tableau dashboard.

**[▶ Open the live dashboard on Tableau Public](https://public.tableau.com/app/profile/johnattan.acosta/viz/USInstitutionalCommonOwnership/ExecutiveSummary)**

---

## Key findings

| | Finding |
|---|---|
| **~81%** | of all common-ownership concentration (MHHI Δ) comes from three managers: Vanguard, BlackRock and State Street. |
| **~3,960 pts** | average MHHI Δ across sectors, roughly 40× the 100-point change that triggers scrutiny under the 2023 DOJ/FTC Merger Guidelines. |
| **1,770 → 8,290** | Banks look competitive on traditional HHI but highly concentrated once shared owners are counted. Semiconductors (2,260 → 8,570) and Software (3,520 → 9,230) follow the same pattern. |
| **400–860 pts** | the much smaller effect in sectors that were already concentrated (Computer Hardware, IT Services). Common ownership matters most where competition looks healthiest. |
| **+78%** | rise in MHHI Δ for IT Services between 2020 and 2025; Computer Hardware ×2.8, Software +16%, Semiconductors −15%. |
| **0.98** | ownership overlap between Microsoft and Oracle (3,611 shared institutions). The five most-linked pairs are all in Software, all with Vanguard as top shared holder. |

Vanguard contributes more to MHHI Δ than BlackRock (≈8,200 vs ≈6,100 points per quarter) despite smaller global AUM, because its stakes are larger and more uniform across rival firms, which is exactly what the MHHI measures.

## Dashboard

| Page | Content |
|---|---|
| **1. Executive Summary** | AUM analysed, average MHHI Δ, industries covered, Big Three share; quarterly AUM of the top 5 managers; top 10 institutions by systemic weight |
| **2. Market Concentration** | HHI vs MHHI by sector (each line = the jump caused by common ownership); MHHI decomposition by sector and year; year and sector filters |
| **3. Network & Regulatory Watch** | Ownership-overlap heatmap of the 15 largest firms per sector; top 10 most-linked competitor pairs; economic insights |

![Executive Summary](docs/images/page1_executive_summary.png)
![Market Concentration](docs/images/page2_market_concentration.png)
![Network & Regulatory Watch](docs/images/page3_network_regulatory_watch.png)

---

## Architecture

```mermaid
flowchart LR
    A[SEC Form 13F<br/>data sets] --> B[Python ETL<br/>scripts 03–05b]
    C[SEC XBRL API<br/>shares outstanding] --> B
    D[Yahoo Finance<br/>prices & splits] --> B
    E[OpenFIGI<br/>CUSIP → ticker] --> B
    B --> F[Analytics<br/>HHI · MHHI · NetworkX<br/>scripts 06–08]
    F --> G[(Supabase<br/>PostgreSQL + RLS)]
    G --> H[CSV export<br/>scripts 10–11]
    H --> I[Tableau Public<br/>dashboard]
```

## Methodology

**Market shares.** Each firm's share *s_j* of its SIC4 sector, based on market capitalisation (shares outstanding × quarter-end price, both on the same split basis).

**Ownership.** For each institution *i* and firm *j*, β_ij = value held / market cap. Share classes of the same company (e.g. GOOG and GOOGL) are combined.

**Traditional HHI**

$$HHI = \sum_j s_j^2$$

**Modified HHI** (Salop & O'Brien 2000; Azar, Schmalz & Tecu 2018), assuming proportional control (an investor's control weight equals its ownership share):

$$MHHI = HHI + \underbrace{\sum_j \sum_{k \neq j} s_j \, s_k \, \frac{\sum_i \beta_{ij}\,\beta_{ik}}{\sum_i \beta_{ij}^2}}_{\Delta MHHI}$$

The fraction inside the sum is the profit weight κ_jk (Backus, Conlon & Sinkinson 2021): how much firm *j*'s owners care about firm *k*'s profits relative to their own.

**Systemic weight of an institution.** Each institution's exact contribution to ΔMHHI. Contributions sum exactly to the sector ΔMHHI (checked in the pipeline to 0.0 difference).

**Competitor network.** A bipartite graph (institutions ↔ firms) built with NetworkX and projected onto firms. Edge weight = cosine similarity of two firms' ownership vectors (0 = no shared owners, 1 = identical ownership structure). Node metrics: strength, eigenvector centrality, Louvain communities on links ≥ 0.8. The NetworkX projection is cross-checked against the matrix computation.

## Data quality

Three issues in the raw data would have distorted the results. Each was found with a diagnostic script (`scripts/diagnostics/`), fixed at its source, and logged.

| Issue | Evidence | Fix |
|---|---|---|
| **SEC unit change (Jan 2023)**: 13F values moved from thousands to dollars, but some filers already reported in dollars earlier | 1–1.4% of 2020–2022 rows had an implied price ~1,000× the market price; 1,883 firm-quarters showed >100% institutional ownership | Filings where most rows are ~1,000× off are rescaled as a whole (664 filings). Remaining outliers (1.1% of rows) dropped |
| **XBRL share-count scaling errors** | e.g. UCTT reported 39.9 shares outstanding instead of 39.9 million | Only when the share count is off by 10× *and* ownership exceeds 150% (to avoid flagging real dilutions in penny stocks): interpolated from neighbouring quarters (6 cases); 5 remaining firm-quarters excluded |
| **13F "NEW HOLDINGS" amendments** | BlackRock's 2021 Q4 in-scope value showed $31B instead of ~$906B | Amendments add to the original filing rather than replace it, and large managers report one line per sub-adviser. Lines are now summed within each filing and across original + amendments (affected 1,597 manager-quarters, 684 managers) |

After cleaning, median institutional ownership is 68%, the maximum is 148%, and the share of firm-quarters above 100% is stable across years (3.5–4.9%, 8.3% in 2025).

## Data model (Supabase / PostgreSQL)

Star schema with row-level security (read-only for authenticated users and a dedicated BI role; no access through the public API key).

| Table | Rows | Description |
|---|---|---|
| `dim_institutions` | 9,706 | 13F filers: official name, investor type (heuristic), parent group |
| `dim_securities` | 321 | One primary CUSIP per firm, ticker, sector |
| `dim_sectors` | 5 | SIC4 sectors (Technology / Finance) |
| `fact_holdings` | 1.06M | Institution × firm × quarter: shares, value, ownership % |
| `fact_market_shares` | 6,450 | Firm market cap and sector share per quarter |
| `fact_concentration_metrics` | 120 | HHI, MHHI, MHHI Δ and network metrics per sector-quarter |
| `fact_network_edges` | 193,401 | Competitor pairs: overlap, κ in both directions, top shared institution |
| `fact_network_nodes` | 6,450 | Firm centrality and community per quarter |
| `fact_institution_systemic_weight` | 86,534 | Institution contribution to MHHI Δ |

Views: `vw_common_ownership_analytics`, `vw_competitor_pairs`, `vw_institution_systemic_rank`.

To stay within the 500 MB free tier, holdings are stored in detail for the top 1,000 institutions (96% of in-scope value) and the rest are aggregated into one row, so all totals still add up exactly.

## Repository structure

```
├── scripts/
│   ├── 03_merge_quarter.py            # per-quarter merge (feeds the CUSIP list for 04)
│   ├── 03b_global_filings.py          # index of all filings, latest per manager-period
│   ├── 03c_positions_global.py        # positions for all quarters, units, splits, amendments
│   ├── 04_map_sectors.py              # CUSIP → ticker (OpenFIGI) → SIC (SEC)
│   ├── 05_compute_hhi.py              # prices, shares outstanding, market cap, HHI
│   ├── 05b_fix_units_and_shares.py    # data quality fixes
│   ├── 06_compute_mhhi.py             # MHHI and MHHI Δ
│   ├── 07_build_network.py            # NetworkX graphs, κ, systemic weight
│   ├── 08_build_dimensions.py         # institution and security dimensions
│   ├── 09_load_to_supabase.py         # load star schema (COPY) + integrity checks
│   ├── 10_export_views.py             # export views for the dashboard
│   ├── 11_export_tableau_network.py   # heatmap and pair files for Tableau
│   ├── test_connection.py
│   └── diagnostics/                   # scripts used to find the data issues above
├── sql/
│   ├── 01_create_tables.sql
│   ├── 02_rls_policies.sql
│   └── 03_views.sql
├── docs/
│   ├── processing_log.md
│   ├── units_rule.md
│   └── images/
├── requirements.txt
└── .env.example
```

## How to reproduce

1. **Download the data.** Get the quarterly *Form 13F Data Sets* from the [SEC website](https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets) and unzip each one into a folder named after its quarter (`2020 Q1`, `2020 Q2`, …) inside one directory. Each folder contains `INFOTABLE.tsv`, `SUBMISSION.tsv`, `COVERPAGE.tsv`, etc. Filings for a period usually arrive in the following quarter's data set, so download through 2026 Q2 to cover all 2020–2025 periods.

2. **Set up the environment.**
   ```bash
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env   # then fill in your own values
   ```

3. **Run the pipeline** from the project root:
   ```bash
   python scripts/03_merge_quarter.py "2020 Q1"   # repeat for every quarter folder
   python scripts/04_map_sectors.py
   python scripts/03b_global_filings.py
   python scripts/03c_positions_global.py
   python scripts/05_compute_hhi.py
   python scripts/05b_fix_units_and_shares.py
   python scripts/06_compute_mhhi.py
   python scripts/07_build_network.py
   python scripts/08_build_dimensions.py
   ```

4. **Create the database.** Run `sql/01_create_tables.sql`, `02_rls_policies.sql` and `03_views.sql` in the Supabase SQL editor, then:
   ```bash
   python scripts/09_load_to_supabase.py          # dry run with size estimate
   python scripts/09_load_to_supabase.py --load
   python scripts/10_export_views.py
   python scripts/11_export_tableau_network.py
   ```

5. **Dashboard.** The CSV files in `dashboard/data/` are the sources of the Tableau Public workbook.

## Limitations

- **Proportional control.** MHHI assumes each investor's influence equals its ownership share. In practice, passive funds may vote differently or engage less, so MHHI Δ is an upper-bound style indicator.
- **13F coverage.** Only long positions in US-listed equities by managers above $100M; short positions, non-US holders and individual investors are not included.
- **Market definition.** Sectors are SIC4 codes and shares use market capitalisation, not product-market revenue; antitrust markets are usually defined more narrowly.
- **Investor type** is inferred from filer names with keyword rules and is approximate.
- **An analytical screen, not a legal assessment.** The DOJ/FTC thresholds apply to HHI in merger review; applying them to MHHI is an analogy.

## Tech stack

Python (pandas, NumPy, NetworkX, SQLAlchemy, yfinance) · PostgreSQL on Supabase (row-level security, views) · Tableau Public · SEC EDGAR (13F data sets, XBRL API) · OpenFIGI

## References

- Azar, J., Schmalz, M. C. & Tecu, I. (2018). Anticompetitive Effects of Common Ownership. *Journal of Finance*, 73(4).
- Backus, M., Conlon, C. & Sinkinson, M. (2021). Common Ownership in America: 1980–2017. *American Economic Journal: Microeconomics*, 13(3).
- O'Brien, D. P. & Salop, S. C. (2000). Competitive Effects of Partial Ownership: Financial Interest and Corporate Control. *Antitrust Law Journal*, 67(3).
- U.S. Department of Justice & Federal Trade Commission (2023). *Merger Guidelines*.

## Author

**Johnattan Acosta**, Financial Data Analyst · London
