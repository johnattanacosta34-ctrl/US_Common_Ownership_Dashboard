"""
Follows one institution through the pipeline: filings used, positions and value per quarter.
Found the BlackRock 2021 Q4 drop (NEW HOLDINGS amendment bug in 03c).

usage: python scripts/diagnostics/06d_check_institution.py 0001364742
"""
import sys

import pandas as pd

PROC = "data/processed"
CIK = sys.argv[1] if len(sys.argv) > 1 else "0001364742"

f = pd.read_csv(f"{PROC}/global_filings_26q.csv", dtype=str)
f = f[f["CIK"] == CIK].sort_values(["PERIODOFREPORT", "FILING_DATE"])
print(f"--- 1. Filings for CIK {CIK} ---")
print(f[["PERIODOFREPORT", "ACCESSION_NUMBER", "FILING_DATE", "SUBMISSIONTYPE",
         "AMENDMENTTYPE", "IS_LATEST"]].to_string(index=False))

raw = pd.read_csv(f"{PROC}/positions_global_26q.csv", dtype={"CIK": str},
                  usecols=["CIK", "PERIODOFREPORT", "VALUE_USD"])
raw = raw[raw["CIK"] == CIK]
raw["QUARTER_END"] = (pd.to_datetime(raw["PERIODOFREPORT"], format="%d-%b-%Y")
                      + pd.offsets.QuarterEnd(0)).dt.date.astype(str)
a = raw.groupby("QUARTER_END").agg(RAW_ROWS=("VALUE_USD", "size"),
                                   RAW_VALUE_BN=("VALUE_USD", "sum"))

cl = pd.read_csv(f"{PROC}/positions_clean.csv", dtype={"INST_CIK": str},
                 usecols=["INST_CIK", "QUARTER_END", "VALUE_USD", "FILING_RESCALED"])
cl = cl[cl["INST_CIK"] == CIK]
b = cl.groupby("QUARTER_END").agg(CLEAN_ROWS=("VALUE_USD", "size"),
                                  CLEAN_VALUE_BN=("VALUE_USD", "sum"),
                                  RESCALED_ROWS=("FILING_RESCALED", "sum"))

out = a.join(b, how="outer")
out["RAW_VALUE_BN"] = (out["RAW_VALUE_BN"] / 1e9).round(1)
out["CLEAN_VALUE_BN"] = (out["CLEAN_VALUE_BN"] / 1e9).round(1)
print(f"\n--- 2. Positions and value by quarter (all securities / in-scope) ---")
print(out.to_string())