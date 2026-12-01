import os

import numpy as np
import pandas as pd
import yfinance as yf
from dotenv import load_dotenv

load_dotenv()
DATA_DIR = os.getenv("DATA_DIR")
PROC = "data/processed"
CUTOFF = pd.Timestamp("2023-01-03")
KEY = ["CIK", "PERIODOFREPORT"]

# 1. Filing metadata for the 26 quarter ends
filings = pd.read_csv(f"{PROC}/global_filings_26q.csv", dtype=str)
filings["FILING_DATE"] = pd.to_datetime(filings["FILING_DATE"])
filings["IS_LATEST"] = filings["IS_LATEST"] == "True"
filings["AMENDMENTTYPE"] = filings["AMENDMENTTYPE"].fillna("")

# 2. Manager-periods whose winning filing is NEW HOLDINGS
latest = filings[filings["IS_LATEST"]]
nh_keys = latest.loc[latest["AMENDMENTTYPE"].str.contains("NEW HOLDINGS"), KEY].drop_duplicates()
nh_keys["IS_NH"] = True
filings = filings.merge(nh_keys, on=KEY, how="left")
filings["IS_NH"] = filings["IS_NH"].fillna(False).astype(bool)

# 3. Accessions to read: the winner for normal cases, all filings for NH cases
keep_acc = set(filings.loc[~filings["IS_NH"] & filings["IS_LATEST"], "ACCESSION_NUMBER"])
keep_acc |= set(filings.loc[filings["IS_NH"], "ACCESSION_NUMBER"])
meta = filings[["ACCESSION_NUMBER", "CIK", "PERIODOFREPORT", "FILING_DATE", "IS_NH"]]

# 4. Read holdings folder by folder: common shares only, no options
frames = []
for folder, grp in filings.groupby("FOLDER"):
    accs = set(grp["ACCESSION_NUMBER"]) & keep_acc
    if not accs:
        continue
    info = pd.read_csv(os.path.join(DATA_DIR, folder, "INFOTABLE.tsv"), sep="\t", dtype=str,
                       low_memory=False,
                       usecols=["ACCESSION_NUMBER", "CUSIP", "VALUE", "SSHPRNAMT",
                                "SSHPRNAMTTYPE", "PUTCALL"])
    info = info[info["ACCESSION_NUMBER"].isin(accs)
                & (info["SSHPRNAMTTYPE"] == "SH") & info["PUTCALL"].isna()]
    frames.append(info)

pos = pd.concat(frames, ignore_index=True).merge(meta, on="ACCESSION_NUMBER", how="left")
pos["VALUE"] = pd.to_numeric(pos["VALUE"], errors="coerce")
pos["SSHPRNAMT"] = pd.to_numeric(pos["SSHPRNAMT"], errors="coerce")

# 5. NEW HOLDINGS amendments ADD holdings to the original filing.
nh = (pos[pos["IS_NH"]]
      .groupby(KEY + ["ACCESSION_NUMBER", "FILING_DATE", "CUSIP"], as_index=False)
      .agg(VALUE=("VALUE", "sum"), SSHPRNAMT=("SSHPRNAMT", "sum")))
nh = nh.sort_values(["FILING_DATE", "ACCESSION_NUMBER"])
refiled = nh.duplicated(KEY + ["CUSIP", "VALUE", "SSHPRNAMT"], keep="first")
nh = nh[~refiled]
nh["IS_NH"] = True
pos = pd.concat([pos[~pos["IS_NH"]], nh], ignore_index=True)
print("NEW HOLDINGS manager-periods combined:", len(nh_keys))
print("NEW HOLDINGS lines dropped as exact re-filings:", int(refiled.sum()))

# 6. Unit rule, step 1: filing date before 2023-01-03 means thousands
pos["VALUE_USD"] = np.where(pos["FILING_DATE"] < CUTOFF, pos["VALUE"] * 1000, pos["VALUE"])

# 7. Unit rule, step 2: price ratio against the median of the same CUSIP and period
pos["PRICE_USD"] = pos["VALUE_USD"] / pos["SSHPRNAMT"].replace(0, np.nan)
median = pos.groupby(["PERIODOFREPORT", "CUSIP"])["PRICE_USD"].transform("median")
ratio = pos["PRICE_USD"] / median
fix = (ratio > 0.0005) & (ratio <= 0.002)
pos.loc[fix, "VALUE_USD"] = pos.loc[fix, "VALUE_USD"] * 1000
print("Step 2 rows scaled by price ratio:", int(fix.sum()))

# 8. Restrict to in-scope CUSIP (technology and banks) before the split step
scope = pd.read_csv(f"{PROC}/cusip_sector_map.csv", dtype=str)
scope = (scope[scope["IN_SCOPE"] == "True"].dropna(subset=["TICKER"])
         [["CUSIP", "TICKER"]].drop_duplicates("CUSIP"))
pos = pos.merge(scope, on="CUSIP", how="inner")
print("Rows in scope:", len(pos))

# 9. Restate shares to the current split basis, row by row.
#    Factor = product of splits after the filing date of that row.
split_cache = {}

def splits_of(ticker):
    if ticker not in split_cache:
        s = yf.Ticker(ticker).splits
        if s is None or len(s) == 0:
            s = pd.Series(dtype=float)
        s = s[s > 0]
        idx = pd.DatetimeIndex(s.index).tz_localize(None).normalize() if len(s) else pd.DatetimeIndex([])
        split_cache[ticker] = pd.Series(np.asarray(s.values, dtype=float), index=idx)
    return split_cache[ticker]

def factor_after(ticker, filed):
    s = splits_of(ticker)
    after = s[s.index > filed]
    return float(after.prod()) if len(after) else 1.0

pairs = pos[["TICKER", "FILING_DATE"]].drop_duplicates().copy()
pairs["SPLIT_FACTOR"] = [factor_after(t, d) for t, d in zip(pairs["TICKER"], pairs["FILING_DATE"])]
pos = pos.merge(pairs, on=["TICKER", "FILING_DATE"], how="left")
pos["SSHPRNAMT_CURRENT"] = pos["SSHPRNAMT"] * pos["SPLIT_FACTOR"]

# 10. Aggregate: one row per manager, period and security, in current share basis
positions = (pos.groupby(KEY + ["CUSIP"], as_index=False)
                .agg(TICKER=("TICKER", "first"),
                     NAMEOFISSUER=("NAMEOFISSUER", "first") if "NAMEOFISSUER" in pos.columns else ("TICKER", "first"),
                     SSHPRNAMT_CURRENT=("SSHPRNAMT_CURRENT", "sum"),
                     VALUE_USD=("VALUE_USD", "sum")))
positions.to_csv(f"{PROC}/positions_global_26q.csv", index=False)

print("Positions (CIK, PERIOD, CUSIP):", len(positions))

# Control: Apple implied price in filing basis (should stay between 115 and 365 USD)
apple = pos[pos["CUSIP"] == "037833100"].copy()
apple["PRICE"] = apple["VALUE_USD"] / apple["SSHPRNAMT"]
print("Apple median implied price by period (USD):")
print(apple.groupby("PERIODOFREPORT")["PRICE"].median().round(2).to_string())