"""
Index of every 13F-HR filing for the 26 quarter ends, across all SEC folders.

A filing can land in a later folder than its period (late filers, amendments),
so the latest filing per manager and period is decided across all folders.
"""
import glob
import os

import pandas as pd
from dotenv import load_dotenv

load_dotenv()
DATA_DIR = os.getenv("DATA_DIR")
OUT = "data/processed/global_filings_26q.csv"

QUARTER_ENDS = pd.date_range("2020-03-31", "2026-06-30", freq="QE")
PERIODS = set(QUARTER_ENDS.strftime("%d-%b-%Y").str.upper())

frames = []
for folder in sorted(glob.glob(os.path.join(DATA_DIR, "*"))):
    sub_path = os.path.join(folder, "SUBMISSION.tsv")
    cov_path = os.path.join(folder, "COVERPAGE.tsv")
    if not (os.path.exists(sub_path) and os.path.exists(cov_path)):
        continue
    sub = pd.read_csv(sub_path, sep="\t", dtype=str,
                      usecols=["ACCESSION_NUMBER", "CIK", "PERIODOFREPORT",
                               "SUBMISSIONTYPE", "FILING_DATE"])
    cov = pd.read_csv(cov_path, sep="\t", dtype=str,
                      usecols=["ACCESSION_NUMBER", "AMENDMENTTYPE"])
    s = sub.merge(cov, on="ACCESSION_NUMBER", how="left")
    s["AMENDMENTTYPE"] = s["AMENDMENTTYPE"].fillna("")
    s["FOLDER"] = os.path.basename(folder)
    frames.append(s)

s = pd.concat(frames, ignore_index=True)
s = s[s["SUBMISSIONTYPE"].str.startswith("13F-HR") & s["PERIODOFREPORT"].isin(PERIODS)]
s["FILING_DATE"] = pd.to_datetime(s["FILING_DATE"], format="%d-%b-%Y")
s = s.drop_duplicates("ACCESSION_NUMBER")

# Latest filing per manager and period, across all folders
s = s.sort_values(["FILING_DATE", "ACCESSION_NUMBER"])
s["IS_LATEST"] = ~s.duplicated(["CIK", "PERIODOFREPORT"], keep="last")

s.to_csv(OUT, index=False)
print("Filings for 26 quarter ends:", len(s))
print("Manager-periods:", s.groupby(["CIK", "PERIODOFREPORT"]).ngroups)
print("Latest filings:", s["IS_LATEST"].sum())
print("Latest filing types:")
print(s.loc[s["IS_LATEST"], "AMENDMENTTYPE"].value_counts().to_string())