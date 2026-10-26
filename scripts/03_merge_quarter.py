import os
import sys

import numpy as np
import pandas as pd
from dotenv import load_dotenv

load_dotenv()
DATA_DIR = os.getenv("DATA_DIR")
if not DATA_DIR:
    raise ValueError("DATA_DIR not found. Add it to your .env file.")

# Quarter folder to process, e.g. "2023 Q1". Default is 2023 Q1.
QUARTER = sys.argv[1] if len(sys.argv) > 1 else "2023 Q1"
BASE = os.path.join(DATA_DIR, QUARTER)
OUT_TAG = QUARTER.replace(" ", "_")

# SEC changed VALUE from thousands to whole dollars on this date (see docs/units_rule.md)
CUTOFF = pd.Timestamp("2023-01-03")

KEY = ["CIK", "PERIODOFREPORT"]

# Read everything as text so CUSIPs and IDs keep their leading zeros
info = pd.read_csv(f"{BASE}/INFOTABLE.tsv", sep="\t", dtype=str, low_memory=False)
cover = pd.read_csv(f"{BASE}/COVERPAGE.tsv", sep="\t", dtype=str)
sub = pd.read_csv(f"{BASE}/SUBMISSION.tsv", sep="\t", dtype=str)

# Keep only common shares (SH) and drop options (Put/Call)
info = info[info["SSHPRNAMTTYPE"] == "SH"].copy()
info = info[info["PUTCALL"].isna()].copy()

# Join the three tables on ACCESSION_NUMBER
merged = info.merge(sub, on="ACCESSION_NUMBER", how="left")
merged = merged.merge(cover, on="ACCESSION_NUMBER", how="left")
merged["AMENDMENTTYPE"] = merged["AMENDMENTTYPE"].fillna("")

print("Rows without submission match:", merged["FILING_DATE"].isna().sum())
print("Rows without cover match:", merged["FILINGMANAGER_NAME"].isna().sum())

# Convert text to numbers and dates
merged["VALUE"] = pd.to_numeric(merged["VALUE"], errors="coerce")
merged["SSHPRNAMT"] = pd.to_numeric(merged["SSHPRNAMT"], errors="coerce")
merged["FILING_DATE"] = pd.to_datetime(merged["FILING_DATE"], format="%d-%b-%Y")

# Diagnostic: manager-periods with more than one filing (original + amendment)
versions = merged.groupby(KEY)["ACCESSION_NUMBER"].nunique()
print("Manager-periods with more than one filing:", (versions > 1).sum())

# One row per filing, with its date and amendment type
filings = (
    merged[KEY + ["ACCESSION_NUMBER", "FILING_DATE", "AMENDMENTTYPE"]]
    .drop_duplicates()
    .sort_values(["FILING_DATE", "ACCESSION_NUMBER"])
)

# Latest filing per manager and period
latest = filings.drop_duplicates(KEY, keep="last")

# Manager-periods whose latest filing is a NEW HOLDINGS amendment
nh_keys = latest.loc[latest["AMENDMENTTYPE"].str.contains("NEW HOLDINGS"), KEY].copy()
nh_keys["IS_NEW_HOLDINGS"] = True
merged = merged.merge(nh_keys, on=KEY, how="left")
merged["IS_NEW_HOLDINGS"] = merged["IS_NEW_HOLDINGS"].fillna(False).astype(bool)

# Rule A (RESTATEMENT or no amendment): keep only the latest filing
keep_latest = merged["ACCESSION_NUMBER"].isin(latest["ACCESSION_NUMBER"]) & ~merged["IS_NEW_HOLDINGS"]
restated = merged[keep_latest]

# Rule B (NEW HOLDINGS): for each manager, period and CUSIP, keep the most recent
# filing that reports that CUSIP. Positions only in the original are kept.
nh_rows = merged[merged["IS_NEW_HOLDINGS"]]
nh_latest_per_cusip = (
    nh_rows[KEY + ["CUSIP", "ACCESSION_NUMBER", "FILING_DATE"]]
    .drop_duplicates()
    .sort_values(["FILING_DATE", "ACCESSION_NUMBER"])
    .drop_duplicates(KEY + ["CUSIP"], keep="last")
)
nh_rows = nh_rows.merge(
    nh_latest_per_cusip[KEY + ["CUSIP", "ACCESSION_NUMBER"]],
    on=KEY + ["CUSIP", "ACCESSION_NUMBER"],
    how="inner",
)

merged = pd.concat([restated, nh_rows], ignore_index=True)
print("Rows with NEW HOLDINGS logic:", len(nh_rows))
print("Rows after keeping one filing per manager-period (NEW HOLDINGS combined):", len(merged))

# Step 1: default unit from the SEC readme, based on FILING_DATE
before_cutoff = merged["FILING_DATE"] < CUTOFF
merged["VALUE_USD"] = merged["VALUE"]
merged.loc[before_cutoff, "VALUE_USD"] = merged["VALUE"] * 1000
merged["UNIT_FIX"] = np.where(before_cutoff, "date_x1000", "none")
print("Step 1 - rows scaled by filing date:", before_cutoff.sum())

# Step 2: check each price against its CUSIP median and fix rows still in thousands
merged["PRICE_USD"] = merged["VALUE_USD"] / merged["SSHPRNAMT"].replace(0, np.nan)
merged["MEDIAN_PRICE"] = merged.groupby("CUSIP")["PRICE_USD"].transform("median")
ratio = merged["PRICE_USD"] / merged["MEDIAN_PRICE"]

still_thousands = (ratio > 0.0005) & (ratio <= 0.002)
merged.loc[still_thousands, "VALUE_USD"] = merged["VALUE_USD"] * 1000
merged.loc[still_thousands, "UNIT_FIX"] = "ratio_x1000"
print("Step 2 - rows scaled by price ratio:", still_thousands.sum())
print(pd.crosstab(before_cutoff, merged["UNIT_FIX"]))

# Recompute prices after both fixes, to flag what still looks wrong
merged["PRICE_USD"] = merged["VALUE_USD"] / merged["SSHPRNAMT"].replace(0, np.nan)
merged["MEDIAN_PRICE"] = merged.groupby("CUSIP")["PRICE_USD"].transform("median")
ratio_final = merged["PRICE_USD"] / merged["MEDIAN_PRICE"]

merged["NEEDS_REVIEW"] = (
    ratio_final.between(0.002, 0.5, inclusive="right")
    | (ratio_final > 2)
    | (ratio_final == 0)
    | ratio_final.isna()
    | np.isinf(ratio_final)
)
print("Rows flagged for review:", merged["NEEDS_REVIEW"].sum())

# Sanity check: Apple's median implied price (expect roughly 100 to 400 USD)
apple_median = merged.loc[merged["CUSIP"] == "037833100", "PRICE_USD"].median()
print("Apple median implied price (USD):", round(apple_median, 2))

# Save rows flagged for review, so they can be inspected by hand
merged[merged["NEEDS_REVIEW"]][
    ["CIK", "FILINGMANAGER_NAME", "CUSIP", "NAMEOFISSUER", "FILING_DATE",
     "PERIODOFREPORT", "VALUE", "SSHPRNAMT", "VALUE_USD", "PRICE_USD", "MEDIAN_PRICE", "UNIT_FIX"]
].to_csv(f"data/processed/needs_review_{OUT_TAG}.csv", index=False)

# Diagnostic: managers with the most step-2 corrections
fixed = merged[merged["UNIT_FIX"] == "ratio_x1000"]
print("Top 5 managers by step-2 fixes:")
print(fixed["FILINGMANAGER_NAME"].value_counts().head(5))

# Aggregate: one row per manager (CIK), period and security (CUSIP)
positions = merged.groupby(
    ["CIK", "PERIODOFREPORT", "CUSIP"], as_index=False
).agg({
    "FILINGMANAGER_NAME": "first",
    "NAMEOFISSUER": "first",
    "SSHPRNAMT": "sum",
    "VALUE_USD": "sum",
})

print("Positions after aggregation:", len(positions))
positions.to_csv(f"data/processed/positions_{OUT_TAG}.csv", index=False)
print("Saved:", f"data/processed/positions_{OUT_TAG}.csv")