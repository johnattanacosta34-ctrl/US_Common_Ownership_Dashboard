"""
Builds the two dimension tables for Supabase.

dim_institutions: official filer name (latest COVERPAGE), investor type and
                  parent group (BlackRock changed CIK in 2024).
dim_securities:   one primary CUSIP per firm (the share class with the most
                  institutional value), issuer name from INFOTABLE, sector.

13F doesn't report investor type, so it's guessed from the filer name with
keyword rules. Treat it as an approximation.
"""
import csv
import glob
import os
import re

import pandas as pd
from dotenv import load_dotenv

load_dotenv()
DATA_DIR = os.getenv("DATA_DIR")
if not DATA_DIR:
    raise ValueError("DATA_DIR not found in .env")

PROC = "data/processed"
INST_OUT = f"{PROC}/dim_institutions.csv"
SEC_OUT = f"{PROC}/dim_securities.csv"
N_INFOTABLE_FOLDERS = 4

SECTORS = {
    "3571": "Electronic Computers",
    "3674": "Semiconductors & Related Devices",
    "7370": "Computer Programming & Data Processing",
    "7372": "Prepackaged Software",
    "6021": "National Commercial Banks",
}

PARENT_GROUP = {
    "0001364742": "BlackRock", "0002012383": "BlackRock",
    "0000102909": "Vanguard", "0000093751": "State Street",
    "0000315066": "Fidelity (FMR)", "0001214717": "Geode Capital",
}
PASSIVE_INDEX = {"0001364742", "0002012383", "0000102909", "0000093751", "0001214717"}
TYPE_OVERRIDE = {
    "0000315066": "Investment Adviser / Asset Manager",   # FMR LLC (Fidelity)
    "0000080255": "Investment Adviser / Asset Manager",   # T. Rowe Price
}

# order matters: first match wins
TYPE_RULES = [
    ("Sovereign Wealth Fund", r"norges bank|investment authority|sovereign|temasek|\bgic\b|government of"),
    ("Pension Fund", r"pension|retirement|teachers|public employees|calpers|calstrs"),
    ("Insurance Company", r"insurance|assurance|reinsurance|mutual life|\blife\b"),
    ("Broker-Dealer / Investment Bank", r"goldman sachs|morgan stanley|jpmorgan|citigroup|\bubs\b|barclays|securities"),
    ("Bank / Trust Company", r"\bbank\b|bancorp|bancshares|national association|\bn\.a\.|trust co"),
    ("Hedge Fund / Alternative", r"hedge|master fund|\blp\b|l\.p\."),
    ("Investment Adviser / Asset Manager", r"asset management|capital management|investment management|"
                                           r"advis|wealth|investments|capital|management|partners"),
]


def read_tsv(path, cols):
    return pd.read_csv(path, sep="\t", dtype=str, usecols=cols,
                       quoting=csv.QUOTE_NONE, on_bad_lines="skip",
                       encoding_errors="replace")


def classify(cik, name):
    if cik in PASSIVE_INDEX:
        return "Passive / Index Manager"
    if cik in TYPE_OVERRIDE:
        return TYPE_OVERRIDE[cik]
    n = name.lower()
    for label, pattern in TYPE_RULES:
        if re.search(pattern, n):
            return label
    return "Other"


def build_institutions():
    files = sorted(glob.glob(os.path.join(DATA_DIR, "*", "COVERPAGE.tsv")))
    print("COVERPAGE files found:", len(files))
    cover = pd.concat([read_tsv(f, ["ACCESSION_NUMBER", "FILINGMANAGER_NAME"]) for f in files])

    filings = pd.read_csv(f"{PROC}/global_filings_26q.csv", dtype=str,
                          usecols=["ACCESSION_NUMBER", "CIK", "FILING_DATE"])
    # keep the name from each filer's most recent filing
    x = (filings.merge(cover, on="ACCESSION_NUMBER")
                .dropna(subset=["FILINGMANAGER_NAME"])
                .sort_values("FILING_DATE")
                .drop_duplicates("CIK", keep="last"))
    names = dict(zip(x["CIK"], x["FILINGMANAGER_NAME"].str.strip()))

    own = pd.read_csv(f"{PROC}/ownership_beta.csv", dtype={"INST_CIK": str}, usecols=["INST_CIK"])
    ciks = sorted(own["INST_CIK"].unique())

    rows = []
    for c in ciks:
        name = names.get(c, f"Unknown filer CIK {c}")
        rows.append({"cik": c, "institution_name": name,
                     "investor_type": classify(c, name),
                     "parent_group": PARENT_GROUP.get(c, name)})
    inst = pd.DataFrame(rows)
    inst.to_csv(INST_OUT, index=False)

    print("Institutions:", len(inst), "| without name:",
          int(inst["institution_name"].str.startswith("Unknown").sum()))
    print("\nInvestor type (heuristic):")
    print(inst["investor_type"].value_counts().to_string())
    print("\nBlackRock CIKs present:")
    print(inst[inst["parent_group"] == "BlackRock"].to_string(index=False))
    return inst


def issuer_names(cusips):
    # newest folders first; stop once every CUSIP has a name
    folders = sorted(glob.glob(os.path.join(DATA_DIR, "*", "INFOTABLE.tsv")))[-N_INFOTABLE_FOLDERS:]
    found = {}
    for f in reversed(folders):
        t = read_tsv(f, ["CUSIP", "NAMEOFISSUER"]).dropna()
        t["CUSIP"] = t["CUSIP"].str.strip().str.upper()
        t = t[t["CUSIP"].isin(cusips - found.keys())]
        if len(t):
            mode = t.groupby("CUSIP")["NAMEOFISSUER"].agg(lambda s: s.str.strip().mode().iat[0])
            found.update(mode.to_dict())
        print(f"  {os.path.basename(os.path.dirname(f))}: names found so far {len(found)}/{len(cusips)}")
        if len(found) == len(cusips):
            break
    return found


def build_securities():
    m = pd.read_csv(f"{PROC}/market_share_clean.csv",
                    dtype={"FIRM_CIK": str, "SIC4": str, "TICKER": str},
                    parse_dates=["QUARTER_END"])
    firms = (m.sort_values("QUARTER_END").drop_duplicates("FIRM_CIK", keep="last")
              [["FIRM_CIK", "TICKER", "SIC4"]])

    p = pd.read_csv(f"{PROC}/positions_clean.csv", dtype={"FIRM_CIK": str, "CUSIP": str},
                    usecols=["FIRM_CIK", "CUSIP", "VALUE_USD"])
    primary = (p.groupby(["FIRM_CIK", "CUSIP"])["VALUE_USD"].sum().reset_index()
                .sort_values("VALUE_USD").drop_duplicates("FIRM_CIK", keep="last")
                [["FIRM_CIK", "CUSIP"]])

    # firms with no 13F holders fall back to the sector map
    cmap = (pd.read_csv(f"{PROC}/cusip_sector_map.csv", dtype=str)[["CUSIP", "CIK"]]
              .dropna().drop_duplicates("CIK").rename(columns={"CIK": "FIRM_CIK"}))
    sec = firms.merge(primary, on="FIRM_CIK", how="left")
    fallback = sec["CUSIP"].isna()
    sec.loc[fallback, "CUSIP"] = sec.loc[fallback, "FIRM_CIK"].map(
        dict(zip(cmap["FIRM_CIK"], cmap["CUSIP"])))
    print("\nFirms:", len(sec), "| primary CUSIP from fallback map:", int(fallback.sum()),
          "| still missing:", int(sec["CUSIP"].isna().sum()))

    print("Looking up issuer names in INFOTABLE:")
    names = issuer_names(set(sec["CUSIP"].dropna()))
    sec["company_name"] = sec["CUSIP"].map(names).fillna(sec["TICKER"])

    sec = sec.rename(columns={"CUSIP": "cusip", "FIRM_CIK": "firm_cik", "TICKER": "ticker"})
    sec["sector_id"] = sec["SIC4"].astype(int)
    sec["sector_name"] = sec["SIC4"].map(SECTORS)
    sec["industry_classification"] = "SIC " + sec["SIC4"] + " - " + sec["sector_name"]
    sec = sec[["cusip", "firm_cik", "ticker", "company_name", "sector_id",
               "sector_name", "industry_classification"]]
    sec.to_csv(SEC_OUT, index=False)

    print("\nSecurities per sector:")
    print(sec["sector_name"].value_counts().to_string())
    print("Duplicate CUSIPs:", int(sec["cusip"].duplicated().sum()))
    return sec


if __name__ == "__main__":
    inst = build_institutions()
    sec = build_securities()

    sw = pd.read_csv(f"{PROC}/institution_systemic_weight.csv", dtype={"INST_CIK": str})
    last = sw["QUARTER_END"].max()
    top = (sw[sw["QUARTER_END"] == last]
           .merge(inst, left_on="INST_CIK", right_on="cik")
           .groupby(["parent_group", "investor_type"])["MHHI_DELTA_CONTRIB"].sum()
           .sort_values(ascending=False).head(10).round(1))
    print(f"\n--- Top 10 by MHHI Delta contribution, {last}, with names ---")
    print(top.to_string())
    print(f"\nSaved: {INST_OUT}, {SEC_OUT}")