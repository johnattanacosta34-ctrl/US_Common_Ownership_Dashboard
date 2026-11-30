"""
06_compute_mhhi.py
Traditional HHI, Modified HHI (MHHI) and MHHI Delta by SIC4 sector and quarter.
Scope: Finance and Technology sectors, 2020Q1-2025Q4.
Input: cleaned files from 05b_fix_units_and_shares.py.
Method: Salop & O'Brien (2000); Azar, Schmalz & Tecu (2018).
Proportional control assumption: control weight = ownership share (beta).
Firm market shares are based on market capitalisation (USD).
"""
import numpy as np
import pandas as pd

PROC = "data/processed"

OWN_OUT = f"{PROC}/ownership_beta.csv"
MHHI_OUT = f"{PROC}/mhhi_by_sic4_quarter.csv"
SHARES_OUT = f"{PROC}/market_share_clean.csv"


# ---------- Load ----------

def load_market_shares():
    m = pd.read_csv(f"{PROC}/market_cap_clean.csv",
                    dtype={"FIRM_CIK": str, "SIC4": str, "TICKER": str},
                    parse_dates=["QUARTER_END"])
    total = m.groupby(["SIC4", "QUARTER_END"])["MARKET_CAP_USD"].transform("sum")
    m["MARKET_SHARE_PCT"] = 100 * m["MARKET_CAP_USD"] / total
    m.to_csv(SHARES_OUT, index=False)
    return m


def load_positions():
    return pd.read_csv(f"{PROC}/positions_clean.csv",
                       dtype={"INST_CIK": str, "FIRM_CIK": str, "CUSIP": str},
                       parse_dates=["QUARTER_END"])


# ---------- Ownership (beta) ----------

def build_ownership(p, m):
    """beta_ij = value held by institution i in firm j / market cap of firm j.
    Share classes of the same firm (e.g. GOOG + GOOGL) are summed."""
    own = (p.groupby(["INST_CIK", "FIRM_CIK", "QUARTER_END"], as_index=False)
             ["VALUE_USD"].sum())
    own = own.merge(m[["FIRM_CIK", "QUARTER_END", "SIC4", "MARKET_CAP_USD"]],
                    on=["FIRM_CIK", "QUARTER_END"], how="inner")
    own["BETA"] = own["VALUE_USD"] / own["MARKET_CAP_USD"]
    own.to_csv(OWN_OUT, index=False)
    return own


# ---------- MHHI ----------

def mhhi_one(shares, own_g):
    firms = shares["FIRM_CIK"].tolist()
    s = shares.set_index("FIRM_CIK")["MARKET_SHARE_PCT"].reindex(firms).to_numpy()
    hhi = float((s ** 2).sum())
    if own_g is None or own_g.empty:
        return hhi, 0.0, 0

    B = (own_g.pivot_table(index="INST_CIK", columns="FIRM_CIK", values="BETA",
                           aggfunc="sum", fill_value=0.0)
              .reindex(columns=firms, fill_value=0.0).to_numpy())
    N = B.T @ B                     # N_jk = sum_i beta_ij * beta_ik
    d = np.diag(N).copy()           # d_j  = sum_i beta_ij^2
    W = np.zeros_like(N)
    ok = d > 0                      # firms with no 13F holders add no delta
    W[ok, :] = N[ok, :] / d[ok, None]
    np.fill_diagonal(W, 0.0)
    delta = float(s @ W @ s)        # sum_j sum_{k!=j} s_j s_k N_jk / N_jj
    return hhi, delta, B.shape[0]


def compute_mhhi(m, own):
    own_groups = {k: g for k, g in own.groupby(["SIC4", "QUARTER_END"])}
    rows = []
    for (sic4, q), shares in m.groupby(["SIC4", "QUARTER_END"]):
        hhi, delta, n_inst = mhhi_one(shares, own_groups.get((sic4, q)))
        rows.append({"SIC4": sic4, "QUARTER_END": q.date(),
                     "N_FIRMS": len(shares), "N_INSTITUTIONS": n_inst,
                     "HHI": hhi, "MHHI_DELTA": delta, "MHHI": hhi + delta})
    out = pd.DataFrame(rows)
    out.to_csv(MHHI_OUT, index=False)
    return out


# ---------- Main ----------

if __name__ == "__main__":
    m = load_market_shares()
    print("Firm-quarters:", len(m), "| sectors:", m["SIC4"].nunique(),
          "| quarters:", m["QUARTER_END"].nunique())

    p = load_positions()
    print("Clean 13F positions:", len(p))

    own = build_ownership(p, m)
    print("Institution-firm-quarter ownership rows:", len(own))

    res = compute_mhhi(m, own)

    print("\n--- Sanity checks ---")
    print("Share sums to 100% per sector-quarter:",
          bool(np.allclose(m.groupby(["SIC4", "QUARTER_END"])["MARKET_SHARE_PCT"].sum(), 100)))
    print("HHI within [0, 10000]:", bool(res["HHI"].between(0, 10000).all()))
    print("MHHI_DELTA >= 0:", bool((res["MHHI_DELTA"] >= -1e-9).all()))
    print("Sector-quarters with MHHI > 10000:", int((res["MHHI"] > 10000).sum()))

    print("\n--- Results: mean by sector, 2020-2025 ---")
    print(res.groupby("SIC4")[["N_FIRMS", "N_INSTITUTIONS", "HHI", "MHHI", "MHHI_DELTA"]]
             .mean().round(0).to_string())

    print("\n--- MHHI_DELTA by year and sector ---")
    res["YEAR"] = pd.to_datetime(res["QUARTER_END"]).dt.year
    print(res.pivot_table(index="YEAR", columns="SIC4", values="MHHI_DELTA",
                          aggfunc="mean").round(0).to_string())
    print("\nSector-quarter rows:", len(res))