"""
10_export_powerbi.py
Export the analytical views from Supabase to CSV files for Power BI
(alternative to a direct PostgreSQL connection from Power BI Desktop).
"""
import os

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine

load_dotenv()
engine = create_engine(os.getenv("DATABASE_URL"))

OUT_DIR = "powerbi/data"
os.makedirs(OUT_DIR, exist_ok=True)

OBJECTS = [
    "vw_common_ownership_analytics",
    "vw_competitor_pairs",
    "vw_institution_systemic_rank",
    "dim_sectors",
]

for name in OBJECTS:
    df = pd.read_sql(f"SELECT * FROM {name}", engine)
    path = f"{OUT_DIR}/{name}.csv"
    df.to_csv(path, index=False)
    size_mb = os.path.getsize(path) / 1e6
    print(f"{name:32s} {len(df):>9,} rows  {size_mb:6.1f} MB  -> {path}")

print("\nDone. Import these CSV files into Power BI Desktop (Get Data -> Text/CSV).")