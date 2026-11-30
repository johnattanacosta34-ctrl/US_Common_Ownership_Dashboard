"""
06c_check_value_scale.py
Test two hypotheses:
 A) Some pre-2023 filers reported VALUE in dollars, so the x1000 conversion
    inflated them (row-level implied price ~1000x market price).
 B) Some XBRL share counts are mis-scaled (market cap far too small).
"""
import pandas as pd

PROC = "data/processed"

m = pd.read_csv(f"{PROC}/market_share_by_firm.csv",
                dtype={"CIK": str, "TICKER": str}, parse_dates=["QUARTER_END"])
m = m.rename(columns={"CIK": "FIRM_CIK"}).drop_duplicates(["FIRM_CIK", "QUARTER_END"])

p = pd.read_csv(f"{PROC}/positions_global_26q.csv", dtype={"CIK": str, "CUSIP": str},
                usecols=["CIK", "PERIODOFREPORT", "CUSIP", "SSHPRNAMT_CURRENT", "VALUE_USD"])
p["QUARTER_END"] = (pd.to_datetime(p["PERIODOFREPORT"], format="%d-%b-%Y")
                    + pd.offsets.QuarterEnd(0))
cmap = (pd.read_csv(f"{PROC}/cusip_sector_map.csv", dtype=str)[["CUSIP", "CIK"]]
          .dropna().drop_duplicates("CUSIP").rename(columns={"CIK": "FIRM_CIK"}))
p = p.merge(cmap, on="CUSIP").merge(
    m[["FIRM_CIK", "QUARTER_END", "CLOSE_SPLIT_ADJ"]], on=["FIRM_CIK", "QUARTER_END"])
p = p[(p["SSHPRNAMT_CURRENT"] > 0) & (p["QUARTER_END"] <= "2025-12-31")]

# --- Hypothesis A: row-level price ratio ---
p["RATIO"] = (p["VALUE_USD"] / p["SSHPRNAMT_CURRENT"]) / p["CLOSE_SPLIT_ADJ"]
p["BUCKET"] = pd.cut(p["RATIO"], [0, 0.002, 0.5, 2, 500, 2000, float("inf")],
                     labels=["~1/1000", "low", "OK (~1)", "high", "~1000x", ">2000x"])
p["YEAR"] = p["QUARTER_END"].dt.year
print("--- A. Row-level price ratio by year (% of rows) ---")
print((pd.crosstab(p["YEAR"], p["BUCKET"], normalize="index") * 100).round(2).to_string())

bad = p[p["BUCKET"] == "~1000x"]
print("\nRows ~1000x:", len(bad), "| distinct filers:", bad["CIK"].nunique())
by_filer = bad.groupby(["CIK", "QUARTER_END"]).size()
tot_filer = p.groupby(["CIK", "QUARTER_END"]).size()
share = (by_filer / tot_filer.reindex(by_filer.index)).round(3)
print("Share of each affected filing's rows that are ~1000x (1.0 = whole filing):")
print(share.describe().round(3).to_string())

# --- Hypothesis B: mis-scaled share counts ---
med = m.groupby("FIRM_CIK")["SHARES_CURRENT"].transform("median")
m["SH_RATIO"] = m["SHARES_CURRENT"] / med
odd = m[(m["SH_RATIO"] < 0.1) | (m["SH_RATIO"] > 10)]
print("\n--- B. Firm-quarters with shares <10% or >10x the firm's median ---")
print("Count:", len(odd), "of", len(m))
print(odd[["TICKER", "QUARTER_END", "SHARES_CURRENT", "SH_RATIO", "SHARE_SOURCE"]]
        .sort_values("SH_RATIO").head(15).round(5).to_string(index=False))