import glob
import os
import time

import pandas as pd
import requests
from dotenv import load_dotenv

load_dotenv()
USER_AGENT = os.getenv("SEC_USER_AGENT")
if not USER_AGENT:
    raise ValueError("SEC_USER_AGENT not found. Add it to your .env file.")

SEC_HEADERS = {"User-Agent": USER_AGENT}
OPENFIGI_URL = "https://api.openfigi.com/v3/mapping"
OPENFIGI_KEY = os.getenv("OPENFIGI_API_KEY")
BATCH_SIZE = 100 if OPENFIGI_KEY else 10
PAUSE_SECONDS = 0.5 if OPENFIGI_KEY else 2.5

# US exchange codes confirmed in OpenFIGI (JPM listed on UN, ORCL on US/UN/UA/UP)
US_EXCHANGES = {"US", "UN", "UA", "UP", "UW"}

# Scope: technology and commercial banks (see docs/processing_log.md)
SCOPE_SIC4 = {"3571", "3674", "7372", "7370", "6021"}

DATA_DIR_PROCESSED = "data/processed"
OUT_CUSIP = f"{DATA_DIR_PROCESSED}/cusip_ticker_map.csv"
OUT_CIK = f"{DATA_DIR_PROCESSED}/cik_sic_map.csv"
OUT_FINAL = f"{DATA_DIR_PROCESSED}/cusip_sector_map.csv"


def all_cusips():
    """Unique CUSIP across all 26 quarterly position files."""
    cusips = set()
    for f in sorted(glob.glob(f"{DATA_DIR_PROCESSED}/positions_*.csv")):
        cusips.update(pd.read_csv(f, usecols=["CUSIP"], dtype=str)["CUSIP"].dropna())
    return sorted(cusips)


def is_common_stock(security_type):
    """OpenFIGI returns both 'Common Stock' and 'CommonStock' for ordinary shares."""
    return (security_type or "").replace(" ", "") == "CommonStock"


def map_cusips_to_tickers(cusips):
    """Step 1: CUSIP -> US ticker with OpenFIGI.
    Uses larger batches and a shorter pause when an API key is set.
    Retries the same batch after a rate-limit response (HTTP 429)."""
    headers = {"Content-Type": "application/json"}
    if OPENFIGI_KEY:
        headers["X-OPENFIGI-APIKEY"] = OPENFIGI_KEY

    rows = []
    for i in range(0, len(cusips), BATCH_SIZE):
        batch = cusips[i:i + BATCH_SIZE]
        body = [{"idType": "ID_CUSIP", "idValue": c} for c in batch]

        while True:
            resp = requests.post(OPENFIGI_URL, json=body, headers=headers, timeout=30)
            if resp.status_code == 429:
                time.sleep(60)
                continue
            resp.raise_for_status()
            break

        for cusip, result in zip(batch, resp.json()):
            listings = [
                d for d in result.get("data", [])
                if d.get("exchCode") in US_EXCHANGES
                and is_common_stock(d.get("securityType"))
            ]
            if listings:
                rows.append({"CUSIP": cusip,
                             "TICKER": listings[0]["ticker"].replace("/", "-"),
                             "STATUS": "mapped"})
            else:
                rows.append({"CUSIP": cusip, "TICKER": None, "STATUS": "no_us_listing"})

        time.sleep(PAUSE_SECONDS)
    return pd.DataFrame(rows)


def load_ticker_to_cik():
    """Step 2: ticker -> CIK from the SEC file (read in memory, not saved)."""
    resp = requests.get("https://www.sec.gov/files/company_tickers.json",
                        headers=SEC_HEADERS, timeout=30)
    resp.raise_for_status()
    return {r["ticker"]: str(r["cik_str"]).zfill(10) for r in resp.json().values()}


def cik_to_sic(ciks):
    """Step 3: CIK -> SIC from data.sec.gov, one request per CIK."""
    rows = []
    for cik in ciks:
        try:
            resp = requests.get(f"https://data.sec.gov/submissions/CIK{cik}.json",
                                headers=SEC_HEADERS, timeout=30)
            resp.raise_for_status()
            d = resp.json()
            rows.append({"CIK": cik, "SIC4": str(d.get("sic", "")).zfill(4),
                         "SIC_DESCRIPTION": d.get("sicDescription"), "STATUS": "ok"})
        except requests.RequestException as e:
            rows.append({"CIK": cik, "SIC4": None, "SIC_DESCRIPTION": None,
                         "STATUS": f"error: {type(e).__name__}"})
        time.sleep(0.2)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    os.makedirs(DATA_DIR_PROCESSED, exist_ok=True)

    cusips = all_cusips()
    print("Unique CUSIP:", len(cusips))

    # Step 1, resumable: map only CUSIP not yet in the cache file
    if os.path.exists(OUT_CUSIP):
        done = pd.read_csv(OUT_CUSIP, dtype=str)
    else:
        done = pd.DataFrame(columns=["CUSIP", "TICKER", "STATUS"])
    pending = [c for c in cusips if c not in set(done["CUSIP"])]
    print("Pending OpenFIGI mapping:", len(pending))

    if pending:
        new = map_cusips_to_tickers(pending)
        done = pd.concat([done, new], ignore_index=True)
        done.to_csv(OUT_CUSIP, index=False)

    print("mapped:", (done["STATUS"] == "mapped").sum())
    print("no_us_listing:", (done["STATUS"] == "no_us_listing").sum())

    # Step 2: ticker -> CIK
    ticker_cik = load_ticker_to_cik()
    mapped = done[done["STATUS"] == "mapped"].copy()
    mapped["CIK"] = mapped["TICKER"].map(ticker_cik)
    mapped.loc[mapped["CIK"].isna(), "STATUS"] = "no_sec_ticker"
    print("no_sec_ticker:", (mapped["STATUS"] == "no_sec_ticker").sum())

    # Step 3: CIK -> SIC, once per unique CIK, resumable
    if os.path.exists(OUT_CIK):
        known = pd.read_csv(OUT_CIK, dtype=str)
    else:
        known = pd.DataFrame(columns=["CIK", "SIC4", "SIC_DESCRIPTION", "STATUS"])
    todo = [c for c in mapped["CIK"].dropna().unique() if c not in set(known["CIK"])]
    print("CIK pending SIC lookup:", len(todo))
    if todo:
        known = pd.concat([known, cik_to_sic(todo)], ignore_index=True)
        known.to_csv(OUT_CIK, index=False)

    # Final table: every mapped CUSIP with its ticker, CIK and SIC
    final = mapped.merge(known, on="CIK", how="left", suffixes=("", "_sic"))
    final["IN_SCOPE"] = final["SIC4"].isin(SCOPE_SIC4)
    final.to_csv(OUT_FINAL, index=False)

    print("In scope (tech and banks):", final["IN_SCOPE"].sum())
    print(final.loc[final["IN_SCOPE"], "SIC4"].value_counts().to_string())