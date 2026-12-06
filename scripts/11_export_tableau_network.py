"""
11_export_tableau_network.py
Export Tableau-ready network files from Supabase (Q4 of each year):
  tableau_heatmap.csv : top-15 firms per sector, full symmetric matrix of
                        ownership overlap (cosine) and kappa, for a heatmap.
  tableau_pairs.csv   : one row per competitor pair (drill-down table) with
                        shared investors, top shared institution and sector MHHI.
"""
import os

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine

load_dotenv()
engine = create_engine(os.getenv("DATABASE_URL"))
OUT = "powerbi/data"
TOP_N = 15
SHORT = {"3571": "Computer Hardware", "3674": "Semiconductors",
         "7370": "IT Services", "7372": "Software", "6021": "Banks"}

firms = pd.read_sql("""
    SELECT ms.filing_date, s.sic4, ds.id AS firm_id, ds.ticker, ds.company_name,
           ms.firm_market_cap_usd, ms.firm_market_share
    FROM fact_market_shares ms
    JOIN dim_securities ds ON ds.id = ms.security_id
    JOIN dim_sectors s     ON s.id  = ms.sector_id
    WHERE EXTRACT(MONTH FROM ms.filing_date) = 12""", engine)

edges = pd.read_sql("""
    SELECT e.filing_date, e.source_firm_id, e.target_firm_id,
           e.n_shared_institutions, e.edge_weight,
           e.kappa_source_target, e.kappa_target_source,
           i.parent_group AS top_shared_institution
    FROM fact_network_edges e
    LEFT JOIN dim_institutions i ON i.id = e.shared_institution_id
    WHERE EXTRACT(MONTH FROM e.filing_date) = 12""", engine)

sector = pd.read_sql("""
    SELECT s.sic4, c.filing_date, c.traditional_hhi, c.modified_hhi_mhhi, c.mhhi_delta
    FROM fact_concentration_metrics c JOIN dim_sectors s ON s.id = c.sector_id
    WHERE EXTRACT(MONTH FROM c.filing_date) = 12""", engine)

# ---------- Top-N firms per sector-quarter ----------
firms["RANK"] = (firms.groupby(["sic4", "filing_date"])["firm_market_cap_usd"]
                      .rank(ascending=False, method="first").astype(int))
top = firms[firms["RANK"] <= TOP_N].copy()
top["SECTOR"] = top["sic4"].map(SHORT)
top["YEAR"] = pd.to_datetime(top["filing_date"]).dt.year

# ---------- Symmetric edge list ----------
fwd = edges.rename(columns={"source_firm_id": "A", "target_firm_id": "B",
                            "kappa_source_target": "KAPPA_A_ON_B"})
rev = edges.rename(columns={"source_firm_id": "B", "target_firm_id": "A",
                            "kappa_target_source": "KAPPA_A_ON_B"})
cols = ["filing_date", "A", "B", "n_shared_institutions", "edge_weight",
        "KAPPA_A_ON_B", "top_shared_institution"]
sym = pd.concat([fwd[cols], rev[cols]], ignore_index=True)

# ---------- Heatmap: full grid (pairs without shared holders = 0) ----------
k = ["filing_date", "sic4", "SECTOR", "YEAR"]
a = top[k + ["firm_id", "ticker", "RANK"]].rename(
    columns={"firm_id": "A", "ticker": "FIRM_A", "RANK": "RANK_A"})
b = top[["filing_date", "sic4", "firm_id", "ticker", "RANK"]].rename(
    columns={"firm_id": "B", "ticker": "FIRM_B", "RANK": "RANK_B"})
grid = a.merge(b, on=["filing_date", "sic4"])
heat = grid.merge(sym, on=["filing_date", "A", "B"], how="left")
diag = heat["A"] == heat["B"]
heat.loc[diag, ["edge_weight", "KAPPA_A_ON_B"]] = 1.0
heat["edge_weight"] = heat["edge_weight"].fillna(0.0)
heat["KAPPA_A_ON_B"] = heat["KAPPA_A_ON_B"].fillna(0.0)
heat = heat.rename(columns={"edge_weight": "OWNERSHIP_OVERLAP",
                            "n_shared_institutions": "N_SHARED_INSTITUTIONS",
                            "top_shared_institution": "TOP_SHARED_INSTITUTION",
                            "filing_date": "QUARTER_END"})
heat = heat[["YEAR", "QUARTER_END", "SECTOR", "FIRM_A", "FIRM_B", "RANK_A", "RANK_B",
             "OWNERSHIP_OVERLAP", "KAPPA_A_ON_B", "N_SHARED_INSTITUTIONS",
             "TOP_SHARED_INSTITUTION"]]
heat.to_csv(f"{OUT}/tableau_heatmap.csv", index=False)

# ---------- Drill-down pairs (each pair once, top-N firms) ----------
info = top[["filing_date", "firm_id", "ticker", "company_name", "firm_market_share",
            "sic4", "SECTOR", "YEAR"]]
p = (edges.merge(info.add_prefix("S_"), left_on=["filing_date", "source_firm_id"],
                 right_on=["S_filing_date", "S_firm_id"])
          .merge(info.add_prefix("T_"), left_on=["filing_date", "target_firm_id"],
                 right_on=["T_filing_date", "T_firm_id"]))
p = p.merge(sector, left_on=["S_sic4", "filing_date"], right_on=["sic4", "filing_date"])
pairs = pd.DataFrame({
    "YEAR": p["S_YEAR"], "QUARTER_END": p["filing_date"], "SECTOR": p["S_SECTOR"],
    "FIRM_A": p["S_ticker"], "COMPANY_A": p["S_company_name"],
    "FIRM_B": p["T_ticker"], "COMPANY_B": p["T_company_name"],
    "PAIR": p["S_ticker"] + " – " + p["T_ticker"],
    "SHARE_A_PCT": p["S_firm_market_share"].round(2),
    "SHARE_B_PCT": p["T_firm_market_share"].round(2),
    "N_SHARED_INSTITUTIONS": p["n_shared_institutions"],
    "OWNERSHIP_OVERLAP": p["edge_weight"].round(3),
    "KAPPA_A_ON_B": p["kappa_source_target"].round(3),
    "KAPPA_B_ON_A": p["kappa_target_source"].round(3),
    "TOP_SHARED_INSTITUTION": p["top_shared_institution"],
    "SECTOR_HHI": p["traditional_hhi"].round(0),
    "SECTOR_MHHI": p["modified_hhi_mhhi"].round(0),
    "SECTOR_MHHI_DELTA": p["mhhi_delta"].round(0),
})
pairs.to_csv(f"{OUT}/tableau_pairs.csv", index=False)

# ---------- Checks ----------
print(f"tableau_heatmap.csv: {len(heat):,} rows | "
      f"{os.path.getsize(f'{OUT}/tableau_heatmap.csv') / 1e6:.1f} MB")
print(f"tableau_pairs.csv:   {len(pairs):,} rows | "
      f"{os.path.getsize(f'{OUT}/tableau_pairs.csv') / 1e6:.1f} MB")
print("Years:", sorted(heat["YEAR"].unique()))
print("Firms per sector (latest year):")
last = heat[heat["YEAR"] == heat["YEAR"].max()]
print(last.groupby("SECTOR")["FIRM_A"].nunique().to_string())
print("Overlap within [0, 1]:", bool(heat["OWNERSHIP_OVERLAP"].between(0, 1 + 1e-9).all()))
print("\nTop 5 most-linked pairs, latest year:")
print(pairs[pairs["YEAR"] == pairs["YEAR"].max()]
      .nlargest(5, "OWNERSHIP_OVERLAP")[["SECTOR", "PAIR", "OWNERSHIP_OVERLAP",
                                         "N_SHARED_INSTITUTIONS", "TOP_SHARED_INSTITUTION"]]
      .to_string(index=False))