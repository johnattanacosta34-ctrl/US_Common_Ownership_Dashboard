"""
09_load_to_supabase.py
Load the star schema into Supabase (PostgreSQL) with COPY.

Free-plan sizing: holdings and systemic weights are kept in detail for the
top-N institutions (by average quarterly in-scope value); all other filers
are aggregated into one 'All other 13F filers' institution, so totals
(AUM, MHHI Delta contributions) remain exact.

Usage:
  python scripts/09_load_to_supabase.py              # dry run: sizes only
  python scripts/09_load_to_supabase.py --load       # truncate + load + verify
  python scripts/09_load_to_supabase.py --top-n 500  # change detail threshold
"""
import argparse
import io
import os

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

PROC = "data/processed"
OTHER_CIK = "OTHER"
EST_BYTES_PER_ROW = 140          # row + indexes, conservative
FREE_PLAN_MB = 500
STR = {"INST_CIK": str, "FIRM_CIK": str, "SIC4": str, "QUARTER_END": str,
       "TOP_SHARED_INST_CIK": str, "SOURCE_FIRM_CIK": str, "TARGET_FIRM_CIK": str}

LOAD_ORDER = ["dim_institutions", "dim_securities", "fact_holdings",
              "fact_market_shares", "fact_concentration_metrics",
              "fact_network_edges", "fact_network_nodes",
              "fact_institution_systemic_weight"]


def read(name, **kw):
    return pd.read_csv(f"{PROC}/{name}.csv", dtype=STR, **kw)


def build_tables(top_n):
    # ---------- Dimensions with explicit ids ----------
    inst = pd.read_csv(f"{PROC}/dim_institutions.csv", dtype=str)
    inst.insert(0, "id", np.arange(1, len(inst) + 1))
    other_id = len(inst) + 1
    inst = pd.concat([inst, pd.DataFrame([{
        "id": other_id, "cik": OTHER_CIK,
        "institution_name": "All other 13F filers (aggregated)",
        "investor_type": "Aggregate", "parent_group": "All other 13F filers"}])],
        ignore_index=True)

    sec = pd.read_csv(f"{PROC}/dim_securities.csv",
                      dtype={"cusip": str, "firm_cik": str, "ticker": str})
    sec.insert(0, "id", np.arange(1, len(sec) + 1))

    inst_id = dict(zip(inst["cik"], inst["id"]))
    sec_id = dict(zip(sec["firm_cik"], sec["id"]))

    # ---------- Top-N institutions ----------
    own = read("ownership_beta")
    shares = (read("positions_clean", usecols=["INST_CIK", "FIRM_CIK", "QUARTER_END",
                                               "SSHPRNAMT_CURRENT"])
              .groupby(["INST_CIK", "FIRM_CIK", "QUARTER_END"], as_index=False)
              ["SSHPRNAMT_CURRENT"].sum())
    own = own.merge(shares, on=["INST_CIK", "FIRM_CIK", "QUARTER_END"], how="left")
    avg_value = (own.groupby(["INST_CIK", "QUARTER_END"])["VALUE_USD"].sum()
                    .groupby("INST_CIK").mean())
    top = set(avg_value.nlargest(top_n).index)
    own["INST_KEY"] = np.where(own["INST_CIK"].isin(top), own["INST_CIK"], OTHER_CIK)
    print(f"Top-{top_n} institutions hold "
          f"{100 * own.loc[own['INST_KEY'] != OTHER_CIK, 'VALUE_USD'].sum() / own['VALUE_USD'].sum():.1f}%"
          " of in-scope 13F value")

    # ---------- fact_holdings ----------
    h = (own.groupby(["INST_KEY", "FIRM_CIK", "QUARTER_END"], as_index=False)
            .agg(shares_held=("SSHPRNAMT_CURRENT", "sum"),
                 market_value_usd=("VALUE_USD", "sum"),
                 cap=("MARKET_CAP_USD", "first")))
    fact_holdings = pd.DataFrame({
        "institution_id": h["INST_KEY"].map(inst_id),
        "security_id": h["FIRM_CIK"].map(sec_id),
        "filing_date": h["QUARTER_END"],
        "shares_held": h["shares_held"].fillna(0).round().astype("int64"),
        "market_value_usd": h["market_value_usd"].round(2),
        "ownership_percentage": 100 * h["market_value_usd"] / h["cap"],
    })

    # ---------- fact_market_shares ----------
    m = read("market_share_clean")
    m["SECTOR_TOTAL"] = m.groupby(["SIC4", "QUARTER_END"])["MARKET_CAP_USD"].transform("sum")
    fact_market_shares = pd.DataFrame({
        "security_id": m["FIRM_CIK"].map(sec_id),
        "sector_id": m["SIC4"].astype(int),
        "filing_date": m["QUARTER_END"],
        "firm_market_cap_usd": m["MARKET_CAP_USD"].round(2),
        "total_market_capitalization": m["SECTOR_TOTAL"].round(2),
        "firm_market_share": m["MARKET_SHARE_PCT"],
        "total_13f_ownership_pct": 100 * m["TOTAL_BETA"],
        "share_source": m["SHARE_SOURCE"],
    })

    # ---------- fact_concentration_metrics ----------
    mh = read("mhhi_by_sic4_quarter")
    net = read("network_sector_summary")[["SIC4", "QUARTER_END", "AVG_COSINE",
                                          "DENSITY_AT_0_8", "N_COMMUNITIES"]]
    edges = read("network_edges")
    kap = pd.concat([edges[["SIC4", "QUARTER_END", "KAPPA_SOURCE_TARGET"]]
                        .rename(columns={"KAPPA_SOURCE_TARGET": "K"}),
                     edges[["SIC4", "QUARTER_END", "KAPPA_TARGET_SOURCE"]]
                        .rename(columns={"KAPPA_TARGET_SOURCE": "K"})])
    med_kappa = kap.groupby(["SIC4", "QUARTER_END"], as_index=False)["K"].median()
    aum = own.groupby(["SIC4", "QUARTER_END"], as_index=False)["VALUE_USD"].sum()
    c = (mh.merge(net, on=["SIC4", "QUARTER_END"], how="left")
           .merge(med_kappa, on=["SIC4", "QUARTER_END"], how="left")
           .merge(aum, on=["SIC4", "QUARTER_END"], how="left"))
    fact_concentration = pd.DataFrame({
        "sector_id": c["SIC4"].astype(int), "filing_date": c["QUARTER_END"],
        "n_firms": c["N_FIRMS"], "n_institutions": c["N_INSTITUTIONS"],
        "traditional_hhi": c["HHI"], "modified_hhi_mhhi": c["MHHI"],
        "mhhi_delta": c["MHHI_DELTA"], "avg_cosine": c["AVG_COSINE"],
        "median_kappa": c["K"], "density_at_0_8": c["DENSITY_AT_0_8"],
        "n_communities": c["N_COMMUNITIES"].astype("Int64"),
        "total_aum_usd": c["VALUE_USD"].round(2),
    })

    # ---------- fact_network_edges ----------
    top_inst = edges["TOP_SHARED_INST_CIK"].where(
        edges["TOP_SHARED_INST_CIK"].isin(top), OTHER_CIK)
    top_inst = top_inst.where(edges["TOP_SHARED_INST_CIK"].notna())
    fact_edges = pd.DataFrame({
        "sector_id": edges["SIC4"].astype(int), "filing_date": edges["QUARTER_END"],
        "source_firm_id": edges["SOURCE_FIRM_CIK"].map(sec_id),
        "target_firm_id": edges["TARGET_FIRM_CIK"].map(sec_id),
        "shared_institution_id": top_inst.map(inst_id).astype("Int64"),
        "n_shared_institutions": edges["N_SHARED_INSTITUTIONS"],
        "edge_weight": edges["EDGE_WEIGHT_COSINE"],
        "kappa_source_target": edges["KAPPA_SOURCE_TARGET"],
        "kappa_target_source": edges["KAPPA_TARGET_SOURCE"],
    })

    # ---------- fact_network_nodes ----------
    nodes = read("network_nodes")
    fact_nodes = pd.DataFrame({
        "security_id": nodes["FIRM_CIK"].map(sec_id),
        "sector_id": nodes["SIC4"].astype(int), "filing_date": nodes["QUARTER_END"],
        "strength": nodes["STRENGTH"],
        "eigenvector_centrality": nodes["EIGENVECTOR_CENTRALITY"],
        "community_id": nodes["COMMUNITY_ID"],
    })

    # ---------- fact_institution_systemic_weight ----------
    sw = read("institution_systemic_weight")
    sw["INST_KEY"] = np.where(sw["INST_CIK"].isin(top), sw["INST_CIK"], OTHER_CIK)
    s = (sw.groupby(["INST_KEY", "SIC4", "QUARTER_END"], as_index=False)
           .agg(contrib=("MHHI_DELTA_CONTRIB", "sum"), n_firms=("N_FIRMS_HELD", "max")))
    v = own.groupby(["INST_KEY", "SIC4", "QUARTER_END"], as_index=False)["VALUE_USD"].sum()
    s = s.merge(v, on=["INST_KEY", "SIC4", "QUARTER_END"], how="left")
    fact_systemic = pd.DataFrame({
        "institution_id": s["INST_KEY"].map(inst_id),
        "sector_id": s["SIC4"].astype(int), "filing_date": s["QUARTER_END"],
        "mhhi_delta_contrib": s["contrib"], "n_firms_held": s["n_firms"],
        "value_usd": s["VALUE_USD"].round(2),
    })

    tables = {
        "dim_institutions": inst[["id", "cik", "institution_name", "investor_type", "parent_group"]],
        "dim_securities": sec[["id", "cusip", "firm_cik", "ticker", "company_name",
                               "sector_id", "sector_name", "industry_classification"]],
        "fact_holdings": fact_holdings,
        "fact_market_shares": fact_market_shares,
        "fact_concentration_metrics": fact_concentration,
        "fact_network_edges": fact_edges,
        "fact_network_nodes": fact_nodes,
        "fact_institution_systemic_weight": fact_systemic,
    }

    # Referential integrity before touching the database
    for name, df in tables.items():
        for col in [c for c in df.columns if c.endswith("_id") and c != "shared_institution_id"]:
            n_missing = int(df[col].isna().sum())
            if n_missing:
                raise ValueError(f"{name}.{col}: {n_missing} rows without a valid id")
    return tables


def copy_df(cur, table, df, chunk=200_000):
    sql = f"COPY {table} ({','.join(df.columns)}) FROM STDIN WITH (FORMAT csv, NULL '')"
    for a in range(0, len(df), chunk):
        buf = io.StringIO()
        df.iloc[a:a + chunk].to_csv(buf, index=False, header=False)
        buf.seek(0)
        if hasattr(cur, "copy_expert"):          # psycopg2
            cur.copy_expert(sql, buf)
        else:                                    # psycopg 3
            with cur.copy(sql) as cp:
                cp.write(buf.getvalue())
    print(f"  loaded {table}: {len(df):,} rows")


def verify(engine):
    with engine.connect() as con:
        print("\n--- Row counts and size in Supabase ---")
        total = 0
        for t in LOAD_ORDER + ["dim_sectors"]:
            n = con.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
            mb = con.execute(text(f"SELECT pg_total_relation_size('{t}')")).scalar() / 1e6
            total += mb
            print(f"  {t:34s} {n:>10,} rows  {mb:8.1f} MB")
        db_mb = con.execute(text("SELECT pg_database_size(current_database())")).scalar() / 1e6
        print(f"  {'TOTAL (tables)':34s} {'':>10}       {total:8.1f} MB")
        print(f"  Whole database: {db_mb:.1f} MB of {FREE_PLAN_MB} MB (Free plan)")

        print("\n--- Integrity checks ---")
        d = con.execute(text("""
            SELECT MAX(ABS(c.mhhi_delta - s.total)) FROM fact_concentration_metrics c
            JOIN (SELECT sector_id, filing_date, SUM(mhhi_delta_contrib) AS total
                  FROM fact_institution_systemic_weight GROUP BY 1, 2) s
              USING (sector_id, filing_date)""")).scalar()
        print("  Max |MHHI Delta - sum of institution contributions|:", round(float(d), 6))
        d = con.execute(text("""
            SELECT MAX(ABS(c.total_aum_usd - h.total)) FROM fact_concentration_metrics c
            JOIN (SELECT ms.sector_id, h.filing_date, SUM(h.market_value_usd) AS total
                  FROM fact_holdings h JOIN fact_market_shares ms
                    ON ms.security_id = h.security_id AND ms.filing_date = h.filing_date
                  GROUP BY 1, 2) h USING (sector_id, filing_date)""")).scalar()
        print("  Max |sector AUM - sum of holdings| (USD):", round(float(d), 2))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--load", action="store_true", help="truncate and load into Supabase")
    ap.add_argument("--top-n", type=int, default=1000)
    args = ap.parse_args()

    tables = build_tables(args.top_n)
    print("\n--- Tables prepared ---")
    est = 0
    for name in LOAD_ORDER:
        mb = len(tables[name]) * EST_BYTES_PER_ROW / 1e6
        est += mb
        print(f"  {name:34s} {len(tables[name]):>10,} rows  ~{mb:7.1f} MB")
    print(f"  Estimated total: ~{est:.0f} MB of {FREE_PLAN_MB} MB (Free plan)")

    if not args.load:
        print("\nDry run only. Nothing was written. Re-run with --load to load.")
        return

    load_dotenv()
    engine = create_engine(os.getenv("DATABASE_URL"))
    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        cur.execute("SET statement_timeout = 0")
        cur.execute(f"TRUNCATE {', '.join(reversed(LOAD_ORDER))} RESTART IDENTITY CASCADE")
        print("\nLoading:")
        for name in LOAD_ORDER:
            copy_df(cur, name, tables[name])
        for t in ["dim_institutions", "dim_securities"]:
            cur.execute(f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), "
                        f"(SELECT MAX(id) FROM {t}))")
        raw.commit()
        print("Committed.")
    except Exception:
        raw.rollback()
        print("Error: transaction rolled back, database unchanged.")
        raise
    finally:
        raw.close()

    verify(engine)


if __name__ == "__main__":
    main()