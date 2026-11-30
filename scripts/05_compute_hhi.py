import json
import os
import time
import urllib.error
import urllib.request

import numpy as np
import pandas as pd
import yfinance as yf
from dotenv import load_dotenv

load_dotenv()
UA = os.getenv("SEC_USER_AGENT")
if not UA:
    raise ValueError("SEC_USER_AGENT not found. Add it to your .env file.")

PROC = "data/processed"
PRICES_OUT = f"{PROC}/quarter_prices.csv"
CAP_OUT = f"{PROC}/quarter_market_cap.csv"
HHI_OUT = f"{PROC}/hhi_by_sic4_quarter.csv"

QUARTER_ENDS = pd.date_range("2020-03-31", "2026-06-30", freq="QE")
BALANCE_TOLERANCE_DAYS = 45   # balance-sheet date should be close to quarter end
COVER_FORWARD_DAYS = 120      # cover-page date comes weeks after quarter end


# ---------- Block 1: prices (validated) ----------

def scope_tickers():
    f = pd.read_csv(f"{PROC}/cusip_sector_map.csv", dtype=str)
    f = f[f["IN_SCOPE"] == "True"].dropna(subset=["TICKER"])
    return sorted(f["TICKER"].unique())


def quarter_prices(ticker):
    hist = yf.Ticker(ticker).history(start="2020-01-01", end="2026-07-10",
                                     auto_adjust=False)
    if hist.empty:
        return []
    close = hist["Close"].copy()
    close.index = close.index.tz_localize(None).normalize()
    splits = hist["Stock Splits"]
    splits = splits[splits > 0]
    splits.index = splits.index.tz_localize(None).normalize()

    rows = []
    for q in QUARTER_ENDS:
        s = close.loc[:q].dropna()
        if s.empty:
            continue
        last_day = s.index[-1]
        adj_close = float(s.iloc[-1])
        after = splits[splits.index > last_day]
        factor = float(after.prod()) if len(after) else 1.0
        rows.append({
            "TICKER": ticker,
            "QUARTER_END": q.date(),
            "LAST_TRADING_DAY": last_day.date(),
            "CLOSE_SPLIT_ADJ": round(adj_close, 4),
            "SPLIT_FACTOR": factor,
            "CLOSE_NOMINAL": round(adj_close * factor, 4),
        })
    return rows


# ---------- Block 2: shares in current basis and market cap ----------

def ticker_splits(ticker):
    """Split history of one ticker, dates without timezone. Empty if unavailable."""
    try:
        s = yf.Ticker(ticker).splits
    except Exception:
        return pd.Series(dtype=float)
    if s is None or len(s) == 0:
        return pd.Series(dtype=float)
    s = s[s > 0]
    idx = pd.DatetimeIndex(s.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    s.index = idx.normalize()
    return s


def split_factor_after(filed, splits):
    """Product of all splits strictly after the filing date."""
    if splits.empty:
        return 1.0
    after = splits[splits.index > filed]
    return float(after.prod()) if len(after) else 1.0


EMPTY = pd.DataFrame(columns=["DATE", "SHARES", "FILED", "SHARES_CURRENT"])


def fetch_shares(cik, concept, splits):
    """Share counts for one CIK and concept, restated to the current split basis.
    For each period end, keep the ORIGINAL filing (earliest FILED), so the
    value and its basis date are consistent."""
    url = f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}/{concept}.json"
    try:
        d = json.load(urllib.request.urlopen(
            urllib.request.Request(url, headers={"User-Agent": UA})))
    except urllib.error.HTTPError:
        return EMPTY.copy()

    rows = [(pd.Timestamp(e["end"]), float(e["val"]), pd.Timestamp(e["filed"]))
            for e in d.get("units", {}).get("shares", []) if float(e["val"]) > 0]
    if not rows:
        return EMPTY.copy()

    df = pd.DataFrame(rows, columns=["DATE", "SHARES", "FILED"])
    df = (df.sort_values(["DATE", "FILED"])
            .drop_duplicates("DATE", keep="first")
            .reset_index(drop=True))
    df["SHARES_CURRENT"] = [s * split_factor_after(f, splits)
                            for s, f in zip(df["SHARES"], df["FILED"])]
    return df.sort_values("DATE").reset_index(drop=True)


def match_shares(prices, balance, cover):
    """Per quarter: balance-sheet shares nearest to quarter end (within 45 days);
    if missing, first cover-page shares after quarter end (within 120 days).
    Market cap = shares in current basis x split-adjusted price (same basis)."""
    q = prices[["TICKER", "QUARTER_END", "CLOSE_SPLIT_ADJ"]].copy()
    q["QUARTER_END"] = pd.to_datetime(q["QUARTER_END"])
    q = q.sort_values("QUARTER_END").reset_index(drop=True)

    out = q.copy()
    out["SHARES_CURRENT"] = np.nan
    out["SHARE_DATE"] = pd.NaT
    out["SHARE_SOURCE"] = "none"

    if not balance.empty:
        b = balance[["DATE", "SHARES_CURRENT"]].rename(
            columns={"DATE": "BAL_DATE", "SHARES_CURRENT": "BAL_SH"})
        a = pd.merge_asof(q, b, left_on="QUARTER_END", right_on="BAL_DATE",
                          direction="nearest",
                          tolerance=pd.Timedelta(days=BALANCE_TOLERANCE_DAYS))
        ok = a["BAL_SH"].notna()
        out.loc[ok, "SHARES_CURRENT"] = a.loc[ok, "BAL_SH"]
        out.loc[ok, "SHARE_DATE"] = a.loc[ok, "BAL_DATE"]
        out.loc[ok, "SHARE_SOURCE"] = "BALANCE_SHEET"

    if not cover.empty:
        c = cover[["DATE", "SHARES_CURRENT"]].rename(
            columns={"DATE": "COV_DATE", "SHARES_CURRENT": "COV_SH"})
        k = pd.merge_asof(q, c, left_on="QUARTER_END", right_on="COV_DATE",
                          direction="forward",
                          tolerance=pd.Timedelta(days=COVER_FORWARD_DAYS))
        fill = out["SHARES_CURRENT"].isna() & k["COV_SH"].notna()
        out.loc[fill, "SHARES_CURRENT"] = k.loc[fill, "COV_SH"]
        out.loc[fill, "SHARE_DATE"] = k.loc[fill, "COV_DATE"]
        out.loc[fill, "SHARE_SOURCE"] = "COVER_PAGE"

    out["MARKET_CAP_USD"] = out["SHARES_CURRENT"] * out["CLOSE_SPLIT_ADJ"]
    return out


# ---------- Block 3: HHI by SIC4 and quarter ----------

def compute_hhi(cap_path=CAP_OUT, out_path=HHI_OUT):
    c = pd.read_csv(cap_path, dtype={"TICKER": str, "CIK": str, "SIC4": str})
    c = c.dropna(subset=["MARKET_CAP_USD"])
    c = c[c["MARKET_CAP_USD"] > 0]
    c = c.drop_duplicates(["CIK", "QUARTER_END"], keep="first")

    total = c.groupby(["SIC4", "QUARTER_END"])["MARKET_CAP_USD"].transform("sum")
    c["MARKET_SHARE_PCT"] = 100 * c["MARKET_CAP_USD"] / total

    hhi = (c.groupby(["SIC4", "QUARTER_END"])
             .agg(N_FIRMS=("CIK", "nunique"),
                  TOTAL_MARKET_CAP_USD=("MARKET_CAP_USD", "sum"),
                  HHI=("MARKET_SHARE_PCT", lambda s: float((s ** 2).sum())))
             .reset_index())
    hhi.to_csv(out_path, index=False)
    c.to_csv(f"{PROC}/market_share_by_firm.csv", index=False)
    return hhi


# ---------- Main ----------

if __name__ == "__main__":
    f = pd.read_csv(f"{PROC}/cusip_sector_map.csv", dtype=str)
    f = f[f["IN_SCOPE"] == "True"].dropna(subset=["TICKER", "CIK"])
    companies = f[["TICKER", "CIK", "SIC4"]].drop_duplicates("CIK")
    print("Tickers in scope:", len(f["TICKER"].unique()))

    if os.path.exists(PRICES_OUT):
        prices = pd.read_csv(PRICES_OUT, dtype={"TICKER": str})
        print("Prices loaded from file:", len(prices))
    else:
        all_rows = []
        for t in scope_tickers():
            all_rows.extend(quarter_prices(t))
            time.sleep(0.3)
        prices = pd.DataFrame(all_rows)
        prices.to_csv(PRICES_OUT, index=False)

    frames, no_shares = [], []
    for _, c in companies.iterrows():
        p = prices[prices["TICKER"] == c["TICKER"]]
        if p.empty:
            continue
        splits = ticker_splits(c["TICKER"])
        balance = fetch_shares(c["CIK"], "us-gaap/CommonStockSharesOutstanding", splits)
        time.sleep(0.2)
        cover = fetch_shares(c["CIK"], "dei/EntityCommonStockSharesOutstanding", splits)
        time.sleep(0.2)
        m = match_shares(p, balance, cover)
        if m["SHARES_CURRENT"].notna().sum() == 0:
            no_shares.append(c["TICKER"])
            continue
        m["TICKER"] = c["TICKER"]
        m["CIK"] = c["CIK"]
        m["SIC4"] = c["SIC4"]
        frames.append(m)

    cap = pd.concat(frames, ignore_index=True)
    cap.to_csv(CAP_OUT, index=False)

    print("Companies with share data:", len(frames))
    print("Companies without share data (excluded, documented):", len(no_shares))
    print("Quarter rows with market cap:", cap["MARKET_CAP_USD"].notna().sum())
    print("SHARE_SOURCE counts:")
    print(cap["SHARE_SOURCE"].value_counts().to_string())

    hhi = compute_hhi()
    print("SIC4-quarter rows:", len(hhi))
    print(hhi.groupby("SIC4")["HHI"].describe()[["mean", "min", "max"]].round(0).to_string())