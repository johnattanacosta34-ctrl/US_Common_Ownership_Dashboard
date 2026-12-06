-- =====================================================================
-- 03_views.sql
-- Analytical views for the dashboard. security_invoker = true so RLS applies.
-- Regulatory flag applies the 2023 DOJ/FTC Merger Guidelines thresholds
-- (highly concentrated > 1,800; change > 100) to MHHI by analogy.
-- This is an analytical screen, not a legal assessment.
-- =====================================================================

DROP VIEW IF EXISTS vw_common_ownership_analytics, vw_competitor_pairs,
                    vw_institution_systemic_rank;

-- 1. Sector-quarter: concentration, common-ownership overlap and network
CREATE VIEW vw_common_ownership_analytics WITH (security_invoker = true) AS
WITH big3 AS (
    SELECT w.sector_id, w.filing_date, SUM(w.mhhi_delta_contrib) AS big3_contrib
    FROM fact_institution_systemic_weight w
    JOIN dim_institutions i ON i.id = w.institution_id
    WHERE i.parent_group IN ('Vanguard', 'BlackRock', 'State Street')
    GROUP BY 1, 2
)
SELECT
    s.sector_group,
    s.sector_name,
    s.sic4,
    c.filing_date,
    EXTRACT(YEAR FROM c.filing_date)::int              AS year,
    'Q' || EXTRACT(QUARTER FROM c.filing_date)::int    AS quarter,
    c.n_firms,
    c.n_institutions,
    c.total_aum_usd,
    c.traditional_hhi,
    c.modified_hhi_mhhi,
    c.mhhi_delta,
    c.mhhi_delta / NULLIF(c.modified_hhi_mhhi, 0)       AS delta_share_of_mhhi,
    c.mhhi_delta / NULLIF(10000 - c.traditional_hhi, 0) AS implied_avg_kappa,
    c.median_kappa,
    c.avg_cosine                                        AS avg_ownership_overlap,
    c.density_at_0_8,
    c.n_communities,
    b.big3_contrib / NULLIF(c.mhhi_delta, 0)            AS big3_share_of_delta,
    CASE
        WHEN c.modified_hhi_mhhi > 1800 AND c.mhhi_delta > 100 THEN 'Highly concentrated'
        WHEN c.modified_hhi_mhhi > 1000                         THEN 'Moderately concentrated'
        ELSE 'Unconcentrated'
    END                                                 AS regulatory_flag
FROM fact_concentration_metrics c
JOIN dim_sectors s ON s.id = c.sector_id
LEFT JOIN big3 b USING (sector_id, filing_date);

-- 2. Competitor pairs (drill-down table and network visual)
CREATE VIEW vw_competitor_pairs WITH (security_invoker = true) AS
SELECT
    e.filing_date,
    s.sector_group,
    s.sector_name,
    a.ticker            AS source_ticker,
    a.company_name      AS source_company,
    b.ticker            AS target_ticker,
    b.company_name      AS target_company,
    e.n_shared_institutions,
    e.edge_weight       AS ownership_overlap,
    e.kappa_source_target,
    e.kappa_target_source,
    i.institution_name  AS top_shared_institution,
    i.parent_group      AS top_shared_group,
    c.modified_hhi_mhhi AS sector_mhhi,
    c.mhhi_delta        AS sector_mhhi_delta
FROM fact_network_edges e
JOIN dim_sectors s     ON s.id = e.sector_id
JOIN dim_securities a  ON a.id = e.source_firm_id
JOIN dim_securities b  ON b.id = e.target_firm_id
LEFT JOIN dim_institutions i ON i.id = e.shared_institution_id
JOIN fact_concentration_metrics c
  ON c.sector_id = e.sector_id AND c.filing_date = e.filing_date;

-- 3. Institution systemic weight (all in-scope sectors), ranked per quarter
CREATE VIEW vw_institution_systemic_rank WITH (security_invoker = true) AS
SELECT
    i.parent_group,
    MIN(i.investor_type)                 AS investor_type,
    w.filing_date,
    SUM(w.mhhi_delta_contrib)            AS mhhi_delta_contrib,
    SUM(w.value_usd)                     AS aum_in_scope_usd,
    RANK() OVER (PARTITION BY w.filing_date
                 ORDER BY SUM(w.mhhi_delta_contrib) DESC) AS systemic_rank
FROM fact_institution_systemic_weight w
JOIN dim_institutions i ON i.id = w.institution_id
GROUP BY i.parent_group, w.filing_date;

GRANT SELECT ON vw_common_ownership_analytics, vw_competitor_pairs,
                vw_institution_systemic_rank TO powerbi_reader, authenticated;
REVOKE ALL ON vw_common_ownership_analytics, vw_competitor_pairs,
              vw_institution_systemic_rank FROM anon;