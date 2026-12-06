-- =====================================================================
-- 01_create_tables.sql
-- US Institutional Common Ownership & Market Concentration Dashboard
-- Scope: Finance and Technology sectors (SIC4), 2020Q1-2025Q4. Currency: USD.
-- Grain: analysis is at FIRM level (share classes such as GOOG/GOOGL are
-- aggregated); dim_securities holds one primary CUSIP per firm.
-- =====================================================================

DROP VIEW  IF EXISTS vw_common_ownership_analytics;
DROP TABLE IF EXISTS fact_institution_systemic_weight, fact_network_nodes,
                     fact_network_edges, fact_concentration_metrics,
                     fact_market_shares, fact_holdings,
                     dim_securities, dim_institutions, dim_sectors CASCADE;

-- ---------- Dimensions ----------

CREATE TABLE dim_sectors (
    id              SMALLINT PRIMARY KEY,            -- SIC4 code as integer
    sic4            VARCHAR(4) UNIQUE NOT NULL,
    sector_name     VARCHAR(150) NOT NULL,
    sector_group    VARCHAR(20)  NOT NULL CHECK (sector_group IN ('Technology', 'Finance'))
);

INSERT INTO dim_sectors (id, sic4, sector_name, sector_group) VALUES
    (3571, '3571', 'Electronic Computers',                          'Technology'),
    (3674, '3674', 'Semiconductors & Related Devices',              'Technology'),
    (7370, '7370', 'Computer Programming & Data Processing',        'Technology'),
    (7372, '7372', 'Prepackaged Software',                          'Technology'),
    (6021, '6021', 'National Commercial Banks',                     'Finance');

CREATE TABLE dim_institutions (
    id                SERIAL PRIMARY KEY,
    cik               VARCHAR(10) UNIQUE NOT NULL,
    institution_name  VARCHAR(255) NOT NULL,
    investor_type     VARCHAR(100),
    parent_group      VARCHAR(255)        -- unifies CIK changes (e.g. BlackRock 2024)
);

CREATE TABLE dim_securities (
    id                       SERIAL PRIMARY KEY,
    cusip                    VARCHAR(9)  UNIQUE NOT NULL,   -- primary CUSIP of the firm
    firm_cik                 VARCHAR(10) UNIQUE NOT NULL,
    ticker                   VARCHAR(20),
    company_name             VARCHAR(255),
    sector_id                SMALLINT NOT NULL REFERENCES dim_sectors(id),
    sector_name              VARCHAR(150),
    industry_classification  VARCHAR(150)
);

-- ---------- Facts ----------

CREATE TABLE fact_holdings (
    id                    BIGSERIAL PRIMARY KEY,
    institution_id        INTEGER  NOT NULL REFERENCES dim_institutions(id),
    security_id           INTEGER  NOT NULL REFERENCES dim_securities(id),
    filing_date           DATE     NOT NULL,                 -- quarter end
    shares_held           BIGINT,
    market_value_usd      NUMERIC(20,2),
    ownership_percentage  DOUBLE PRECISION,                  -- % of firm market cap
    UNIQUE (institution_id, security_id, filing_date)
);

CREATE TABLE fact_market_shares (
    id                           SERIAL PRIMARY KEY,
    security_id                  INTEGER  NOT NULL REFERENCES dim_securities(id),
    sector_id                    SMALLINT NOT NULL REFERENCES dim_sectors(id),
    filing_date                  DATE     NOT NULL,
    firm_market_cap_usd          NUMERIC(20,2),
    total_market_capitalization  NUMERIC(22,2),              -- sector total
    firm_market_share            DOUBLE PRECISION,           -- % of sector
    total_13f_ownership_pct      DOUBLE PRECISION,
    share_source                 VARCHAR(20),
    UNIQUE (security_id, filing_date)
);

CREATE TABLE fact_concentration_metrics (
    id                  SERIAL PRIMARY KEY,
    sector_id           SMALLINT NOT NULL REFERENCES dim_sectors(id),
    filing_date         DATE     NOT NULL,
    n_firms             INTEGER,
    n_institutions      INTEGER,
    traditional_hhi     DOUBLE PRECISION,
    modified_hhi_mhhi   DOUBLE PRECISION,
    mhhi_delta          DOUBLE PRECISION,
    avg_cosine          DOUBLE PRECISION,
    median_kappa        DOUBLE PRECISION,
    density_at_0_8      DOUBLE PRECISION,
    n_communities       INTEGER,
    total_aum_usd       NUMERIC(22,2),                        -- all 13F holdings in sector
    UNIQUE (sector_id, filing_date)
);

CREATE TABLE fact_network_edges (
    id                     SERIAL PRIMARY KEY,
    sector_id              SMALLINT NOT NULL REFERENCES dim_sectors(id),
    filing_date            DATE     NOT NULL,
    source_firm_id         INTEGER  NOT NULL REFERENCES dim_securities(id),
    target_firm_id         INTEGER  NOT NULL REFERENCES dim_securities(id),
    shared_institution_id  INTEGER  REFERENCES dim_institutions(id),  -- top shared holder
    n_shared_institutions  INTEGER,
    edge_weight            DOUBLE PRECISION,                 -- cosine similarity [0,1]
    kappa_source_target    DOUBLE PRECISION,
    kappa_target_source    DOUBLE PRECISION,
    UNIQUE (source_firm_id, target_firm_id, filing_date),
    CHECK (source_firm_id <> target_firm_id)
);

CREATE TABLE fact_network_nodes (
    id                      SERIAL PRIMARY KEY,
    security_id             INTEGER  NOT NULL REFERENCES dim_securities(id),
    sector_id               SMALLINT NOT NULL REFERENCES dim_sectors(id),
    filing_date             DATE     NOT NULL,
    strength                DOUBLE PRECISION,
    eigenvector_centrality  DOUBLE PRECISION,
    community_id            INTEGER,
    UNIQUE (security_id, filing_date)
);

CREATE TABLE fact_institution_systemic_weight (
    id                   SERIAL PRIMARY KEY,
    institution_id       INTEGER  NOT NULL REFERENCES dim_institutions(id),
    sector_id            SMALLINT NOT NULL REFERENCES dim_sectors(id),
    filing_date          DATE     NOT NULL,
    mhhi_delta_contrib   DOUBLE PRECISION,
    n_firms_held         INTEGER,
    value_usd            NUMERIC(20,2),
    UNIQUE (institution_id, sector_id, filing_date)
);

-- ---------- Indexes for dashboard queries ----------
CREATE INDEX idx_holdings_date       ON fact_holdings (filing_date);
CREATE INDEX idx_holdings_security   ON fact_holdings (security_id);
CREATE INDEX idx_edges_sector_date   ON fact_network_edges (sector_id, filing_date);
CREATE INDEX idx_systemic_date       ON fact_institution_systemic_weight (filing_date);