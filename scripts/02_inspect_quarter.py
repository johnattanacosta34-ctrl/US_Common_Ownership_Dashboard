import os

import pandas as pd
from dotenv import load_dotenv

load_dotenv()
DATA_DIR = os.getenv("DATA_DIR")
if not DATA_DIR:
    raise ValueError("DATA_DIR not found. Add it to your .env file.")

BASE = os.path.join(DATA_DIR, "2020 Q1")

# dtype=str keeps CUSIPs with leading zeros (e.g. 00206R102)
sub = pd.read_csv(f"{BASE}/SUBMISSION.tsv", sep="\t", dtype=str)
cover = pd.read_csv(f"{BASE}/COVERPAGE.tsv", sep="\t", dtype=str)
info = pd.read_csv(f"{BASE}/INFOTABLE.tsv", sep="\t", dtype=str, low_memory=False)

print("SUBMISSION rows:", len(sub))
print("COVERPAGE rows:", len(cover))
print("INFOTABLE rows:", len(info))
print(info["SSHPRNAMTTYPE"].value_counts())