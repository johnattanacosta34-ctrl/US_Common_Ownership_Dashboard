"""
05b_fix_units_and_shares.py
Data-quality corrections applied before HHI / MHHI (scope: 2020Q1-2025Q4).

Rule A1: filings where >=50% of rows have implied price ~1000x the market
         price -> filer already reported VALUE in dollars before the 2023
         SEC change; divide the whole filing's VALUE_USD by 1000.
Rule A2: rows whose implied/market price ratio is still outside [0.5, 2]
         after A1 are dropped (isolated filer errors).
Rule B1: firm-quarters whose share count is <10% or >10x the firm's median
         AND whose total 13F ownership exceeds 150% -> XBRL scaling error;
         share count replaced by interpolation from neighbouring quarters.
Rule B2: firm-quarters still above 150% ownership are excluded and logged.
"""
import numpy as np
import pandas as pd

PROC = "data/processed"
START, END = pd.Timestamp("2020-03-31"), pd.Timestamp("2025-12-31")
MAX_OWNERSHIP = 1.5

POS_OUT = f"{PROC}/positions_clean.csv"
CAP_OUT = f"{PROC}/market_cap_clean.csv"
LOG_OUT = f"{PROC}/excluded_firm_quarters.csv"


def load():
    m = pd.read_csv(f"{PROC}/market_share_by_firm.csv",
                    dtype={"CIK": str, "TICKER": str, "SIC4": str},
                    parse_dates=["QUARTER_END"])
    m = m.rename(columns={"CIK": "FIRM_CIK"})
    m = m[(m["QUARTER_END"] >= START) & (m["QUARTER_END"] <= END)]
    m = m.dropna(subset=["MARKET_CAP_USD"]).drop_duplicates(["FIRM_CIK", "QUARTER_END"])
    m = m[["FIRM_CIK", "TICKER", "SIC4", "QUARTER_END", "CLOSE_SPLIT_ADJ",
           "SHARES_CURRENT", "SHARE_SOURCE", "MARKET_CAP_USD"]].copy()

    p = pd.read_csv(f"{PROC}/positions_global_26q.csv", dtype={"CIK": str, "CUSIP": str},
                    usecols=["CIK", "PERIODOFREPORT", "CUSIP",
                             "SSHPRNAMT_CURRENT", "VALUE_USD"])
    p = p.rename(columns={"CIK": "INST_CIK"})
    p["VALUE_USD"] = p["VALUE_USD"].astype(float)
    p["QUARTER_END"] = (pd.to_datetime(p["PERIODOFREPORT"], format="%d-%b-%Y")
                        + pd.offsets.QuarterEnd(0))
    p = p[(p["QUARTER_END"] >= START) & (p["QUARTER_END"] <= END)]
    cmap = (pd.read_csv(f"{PROC}/cusip_sector_map.csv", dtype=str)[["CUSIP", "CIK"]]
              .dropna().drop_duplicates("CUSIP").rename(columns={"CIK": "FIRM_CIK"}))
    p = p.merge(cmap, on="CUSIP").merge(
        m[["FIRM_CIK", "QUARTER_END", "CLOSE_SPLIT_ADJ"]], on=["FIRM_CIK", "QUARTER_END"])
    p = p[p["SSHPRNAMT_CURRENT"] > 0].copy()
    return m, p


def price_ratio(p):
    return (p["VALUE_USD"] / p["SSHPRNAMT_CURRENT"]) / p["CLOSE_SPLIT_ADJ"]


def fix_values(p):
    n0 = len(p)
    p["RATIO"] = price_ratio(p)
    is_1000x = p["RATIO"].between(500, 2000)
    frac = is_1000x.groupby([p["INST_CIK"], p["QUARTER_END"]]).transform("mean")
    p["FILING_RESCALED"] = frac >= 0.5
    p.loc[p["FILING_RESCALED"], "VALUE_USD"] /= 1000
    n_filings = p.loc[p["FILING_RESCALED"], ["INST_CIK", "QUARTER_END"]].drop_duplicates()
    print(f"A1: filings rescaled /1000: {len(n_filings)} "
          f"({p['FILING_RESCALED'].sum()} rows)")

    p["RATIO"] = price_ratio(p)
    ok = p["RATIO"].between(0.5, 2)
    dropped = p[~ok]
    print(f"A2: rows dropped (ratio outside 0.5-2): {len(dropped)} of {n0} "
          f"({100 * len(dropped) / n0:.2f}%)")
    print(dropped.groupby(dropped["QUARTER_END"].dt.year).size()
                 .rename("dropped_rows").to_string())
    return p[ok].drop(columns=["RATIO", "CLOSE_SPLIT_ADJ"])


def total_ownership(p, m):
    held = p.groupby(["FIRM_CIK", "QUARTER_END"])["VALUE_USD"].sum().rename("HELD_USD")
    m = m.drop(columns=["HELD_USD", "TOTAL_BETA"], errors="ignore")
    m = m.merge(held.reset_index(), on=["FIRM_CIK", "QUARTER_END"], how="left")
    m["HELD_USD"] = m["HELD_USD"].fillna(0)
    m["TOTAL_BETA"] = m["HELD_USD"] / m["MARKET_CAP_USD"]
    return m


def fix_shares(m, p):
    m = total_ownership(p, m).sort_values(["FIRM_CIK", "QUARTER_END"]).reset_index(drop=True)
    med = m.groupby("FIRM_CIK")["SHARES_CURRENT"].transform("median")
    sh_ratio = m["SHARES_CURRENT"] / med
    bad = ((sh_ratio < 0.1) | (sh_ratio > 10)) & (m["TOTAL_BETA"] > MAX_OWNERSHIP)
    print(f"\nB1: share counts flagged as XBRL scaling errors: {int(bad.sum())}")
    print(m.loc[bad, ["TICKER", "QUARTER_END", "SHARES_CURRENT", "TOTAL_BETA"]]
           .to_string(index=False))

    m.loc[bad, "SHARES_CURRENT"] = np.nan
    m.loc[bad, "SHARE_SOURCE"] = "INTERPOLATED"
    m["SHARES_CURRENT"] = (m.groupby("FIRM_CIK")["SHARES_CURRENT"]
                            .transform(lambda s: s.interpolate(limit_direction="both")))
    m["MARKET_CAP_USD"] = m["SHARES_CURRENT"] * m["CLOSE_SPLIT_ADJ"]
    m = m.dropna(subset=["MARKET_CAP_USD"])
    return total_ownership(p, m)


def exclude_remaining(m, p):
    excl = m[m["TOTAL_BETA"] > MAX_OWNERSHIP]
    excl[["FIRM_CIK", "TICKER", "SIC4", "QUARTER_END", "SHARES_CURRENT",
          "MARKET_CAP_USD", "TOTAL_BETA", "SHARE_SOURCE"]].to_csv(LOG_OUT, index=False)
    print(f"\nB2: firm-quarters excluded (ownership > {MAX_OWNERSHIP:.0%}): "
          f"{len(excl)} of {len(m)}")
    print(excl.groupby(excl["QUARTER_END"].dt.year).size()
              .rename("excluded").to_string())
    keys = excl[["FIRM_CIK", "QUARTER_END"]]
    m = m.merge(keys, how="left", indicator=True)
    m = m[m["_merge"] == "left_only"].drop(columns="_merge")
    p = p.merge(keys, how="left", indicator=True)
    p = p[p["_merge"] == "left_only"].drop(columns="_merge")
    return m, p


if __name__ == "__main__":
    m, p = load()
    print(f"Loaded: {len(m)} firm-quarters, {len(p)} positions\n")

    p = fix_values(p)
    m = fix_shares(m, p)
    m, p = exclude_remaining(m, p)

    print("\n--- Final check: total 13F ownership per firm-quarter ---")
    print(m["TOTAL_BETA"].describe().round(3).to_string())
    print("Firm-quarters with ownership > 100%:", int((m["TOTAL_BETA"] > 1).sum()))
    print("By year (% > 100%):")
    print((m.assign(OVER=m["TOTAL_BETA"] > 1)
             .groupby(m["QUARTER_END"].dt.year)["OVER"].mean() * 100).round(1).to_string())

    p.to_csv(POS_OUT, index=False)
    m.drop(columns=["HELD_USD"]).to_csv(CAP_OUT, index=False)
    print(f"\nSaved: {POS_OUT} ({len(p)} rows), {CAP_OUT} ({len(m)} rows), {LOG_OUT}")