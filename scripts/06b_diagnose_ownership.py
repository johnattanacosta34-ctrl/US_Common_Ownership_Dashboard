"""
Quick look at the firm-quarters showing more than 100% institutional ownership.
Used while debugging the ownership numbers; not part of the main pipeline.
"""
import pandas as pd

PROC = "data/processed"

own = pd.read_csv(f"{PROC}/ownership_beta.csv",
                  dtype={"INST_CIK": str, "FIRM_CIK": str, "SIC4": str},
                  parse_dates=["QUARTER_END"])
m = pd.read_csv(f"{PROC}/market_share_by_firm.csv",
                dtype={"CIK": str, "TICKER": str}, parse_dates=["QUARTER_END"])
m = m.rename(columns={"CIK": "FIRM_CIK"}).drop_duplicates(["FIRM_CIK", "QUARTER_END"])

# 1. Total ownership by year: is the problem in a specific period?
tot = (own.groupby(["FIRM_CIK", "QUARTER_END"])
          .agg(TOTAL_BETA=("BETA", "sum"), N_INST=("INST_CIK", "nunique"),
               MAX_BETA=("BETA", "max")).reset_index())
tot["YEAR"] = tot["QUARTER_END"].dt.year
print("--- 1. Firm-quarters >100% ownership, by year ---")
print(tot.assign(OVER=tot["TOTAL_BETA"] > 1)
         .groupby("YEAR")["OVER"].agg(["sum", "size"]).to_string())

# 2. Duplicate positions: same institution + CUSIP + quarter more than once
p = pd.read_csv(f"{PROC}/positions_global_26q.csv",
                dtype={"CIK": str, "CUSIP": str},
                usecols=["CIK", "PERIODOFREPORT", "CUSIP", "SSHPRNAMT_CURRENT", "VALUE_USD"])
dup = p.duplicated(["CIK", "PERIODOFREPORT", "CUSIP"], keep=False)
print("\n--- 2. Duplicate rows (same institution, quarter, CUSIP) ---")
print("Rows:", int(dup.sum()), "of", len(p),
      f"({100 * dup.mean():.1f}%) | value share: "
      f"{100 * p.loc[dup, 'VALUE_USD'].sum() / p['VALUE_USD'].sum():.1f}%")
print(p[dup].sort_values(["CIK", "PERIODOFREPORT", "CUSIP"]).head(10).to_string(index=False))

# 3. Worst firm-quarters: is market cap too small, or holdings too big?
worst = (tot.sort_values("TOTAL_BETA", ascending=False).head(15)
            .merge(m[["FIRM_CIK", "QUARTER_END", "TICKER", "SHARES_CURRENT",
                      "CLOSE_SPLIT_ADJ", "MARKET_CAP_USD", "SHARE_SOURCE"]],
                   on=["FIRM_CIK", "QUARTER_END"]))
print("\n--- 3. Top 15 firm-quarters by total ownership ---")
cols = ["TICKER", "QUARTER_END", "TOTAL_BETA", "N_INST", "MAX_BETA",
        "SHARES_CURRENT", "CLOSE_SPLIT_ADJ", "MARKET_CAP_USD", "SHARE_SOURCE"]
print(worst[cols].round(3).to_string(index=False))

# 4. How bad is it? Distribution of the >100% cases
print("\n--- 4. Total ownership buckets ---")
print(pd.cut(tot["TOTAL_BETA"], [0, 0.5, 1, 1.5, 3, 10, 1e12])
        .value_counts().sort_index().to_string())