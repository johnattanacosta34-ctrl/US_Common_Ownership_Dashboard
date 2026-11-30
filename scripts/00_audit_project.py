import os
import subprocess

import pandas as pd
from dotenv import load_dotenv

load_dotenv()
DATA_DIR = os.getenv("DATA_DIR")

# Scope decided for the project: technology and commercial banks
SCOPE_SIC4 = {"3571", "3674", "7372", "7370", "6021"}
SCOPE_NAME = {
    "3571": "Electronic computers (technology, exception)",
    "3674": "Semiconductors (technology)",
    "7372": "Prepackaged software (technology)",
    "7370": "Computer programming and data services (technology)",
    "6021": "National commercial banks (banks)",
}

PROJECT_FILES = {
    "scripts": ["00_audit_project.py", "02_inspect_quarter.py", "03_merge_quarter.py",
                "04_map_sectors.py", "test_connection.py"],
    "sql": ["01_create_tables.sql"],
    "docs": ["processing_log.md", "units_rule.md"],
}


def section(title):
    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)


def check_files():
    section("1. Project files")
    for folder, names in PROJECT_FILES.items():
        for name in names:
            path = os.path.join(folder, name)
            status = "OK" if os.path.exists(path) else "MISSING"
            print(f"[{status:7}] {path}")
    # Files present but not in the expected list
    for folder in ["scripts", "sql", "docs"]:
        if os.path.isdir(folder):
            for name in sorted(os.listdir(folder)):
                if name not in PROJECT_FILES[folder] and not name.startswith("."):
                    print(f"[EXTRA  ] {folder}/{name}  <- not in the expected list")


def check_git():
    section("2. Git: what GitHub would receive")
    try:
        tracked = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout
        print(tracked.strip())
        ignored = subprocess.run(["git", "check-ignore", "-v", "data/processed", ".env"],
                                 capture_output=True, text=True).stdout
        print("\nIgnored paths:")
        print(ignored.strip() or "(none reported)")
    except Exception as e:
        print("Git check failed:", e)


def check_scope():
    section("3. Scope check on processed data")
    path = "data/processed/cusip_sector_map.csv"
    if not os.path.exists(path):
        print("cusip_sector_map.csv not found. Mapping has not been run with the current scope.")
        return
    m = pd.read_csv(path, dtype=str)
    m["SIC4"] = m["SIC4"].fillna("").str.zfill(4)
    print("Rows:", len(m))
    print("Rows with SIC4 in scope:", m["SIC4"].isin(SCOPE_SIC4).sum())
    print("Rows with SIC4 outside scope:", (~m["SIC4"].isin(SCOPE_SIC4) & (m["SIC4"] != "0000")).sum())
    print("\nSIC4 codes found (top 15 by count):")
    print(m["SIC4"].value_counts().head(15).to_string())


def check_positions():
    section("4. Position files")
    if not DATA_DIR:
        print("DATA_DIR not set in .env")
    folder = "data/processed"
    files = sorted(f for f in os.listdir(folder) if f.startswith("positions_"))
    print("positions_*.csv files:", len(files))
    if files:
        print("Quarters:", files[0], "to", files[-1])
    # Check that each positions file has the expected columns
    expected = {"CIK", "PERIODOFREPORT", "CUSIP", "FILINGMANAGER_NAME", "NAMEOFISSUER", "SSHPRNAMT", "VALUE_USD"}
    if files:
        cols = set(pd.read_csv(os.path.join(folder, files[0]), nrows=0).columns)
        print("Columns match expected:", expected.issubset(cols))
        print("Missing columns:", expected - cols or "none")


def check_leftovers():
    section("5. Files to remove (leftovers)")
    candidates = [
        "data/processed/suspicious_rows_2023_Q1.csv",
        "data/processed/top_cusips_2023_Q1.csv",
    ]
    candidates += [f"data/processed/{f}" for f in os.listdir("data/processed") if f.startswith("needs_review_")]
    for p in candidates:
        if os.path.exists(p):
            print("TO REMOVE:", p)


if __name__ == "__main__":
    check_files()
    check_git()
    check_scope()
    check_positions()
    check_leftovers()
    print("\nAudit finished. Nothing was modified.")