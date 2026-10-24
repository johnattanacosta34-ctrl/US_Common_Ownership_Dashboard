-- Dimension: institutional investors (13F filers)
CREATE TABLE IF NOT EXISTS dim_institutions (
    id              SERIAL PRIMARY KEY,
    cik             VARCHAR(10) UNIQUE NOT NULL,
    institution_name VARCHAR(255) NOT NULL,
    investor_type   VARCHAR(100)
);

-- Dimension: securities
CREATE TABLE IF NOT EXISTS dim_securities (
    id                      SERIAL PRIMARY KEY,
    cusip                   VARCHAR(9) UNIQUE NOT NULL,
    ticker                  VARCHAR(20),
    company_name            VARCHAR(255),
    sector_name             VARCHAR(100),
    industry_classification VARCHAR(150)
);

-- Fact: quarterly holdings per institution and security
CREATE TABLE IF NOT EXISTS fact_holdings (
    id                    SERIAL PRIMARY KEY,
    institution_id        INTEGER NOT NULL REFERENCES dim_institutions(id),
    security_id           INTEGER NOT NULL REFERENCES dim_securities(id),
    filing_date           DATE NOT NULL,
    shares_held           BIGINT,
    market_value_usd      NUMERIC(20,2),
    ownership_percentage  NUMERIC(10,6),
    UNIQUE (institution_id, security_id, filing_date)
);

-- Fact: total market capitalization and firm market share
CREATE TABLE IF NOT EXISTS fact_market_shares (
    id                       SERIAL PRIMARY KEY,
    security_id              INTEGER NOT NULL REFERENCES dim_securities(id),
    filing_date              DATE NOT NULL,
    total_market_capitalization NUMERIC(20,2),
    firm_market_share        NUMERIC(10,6),
    UNIQUE (security_id, filing_date)
);

-- Fact: concentration metrics per sector and quarter
CREATE TABLE IF NOT EXISTS fact_concentration_metrics (
    id                  SERIAL PRIMARY KEY,
    sector_id           INTEGER NOT NULL,
    filing_date         DATE NOT NULL,
    traditional_hhi     NUMERIC(12,4),
    modified_hhi_mhhi   NUMERIC(12,4),
    mhhi_delta          NUMERIC(12,4),
    UNIQUE (sector_id, filing_date)
);

-- Fact: network edges between competing firms via shared institutions
CREATE TABLE IF NOT EXISTS fact_network_edges (
    id                    SERIAL PRIMARY KEY,
    filing_date           DATE NOT NULL,
    source_firm_id        INTEGER NOT NULL REFERENCES dim_securities(id),
    target_firm_id        INTEGER NOT NULL REFERENCES dim_securities(id),
    shared_institution_id INTEGER NOT NULL REFERENCES dim_institutions(id),
    edge_weight           NUMERIC(12,6)
);