-- =====================================================================
-- 02_rls_policies.sql
-- Row Level Security: tables are read-only for authenticated users and for
-- a read-only BI role (powerbi_reader, name kept from the original Power BI plan). The public 'anon' API key gets no rows.
-- The reader password is set separately in the SQL editor (never committed).
-- =====================================================================

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'powerbi_reader') THEN
        CREATE ROLE powerbi_reader NOLOGIN;
    END IF;
END $$;

GRANT USAGE ON SCHEMA public TO powerbi_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO powerbi_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO powerbi_reader;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'dim_sectors', 'dim_institutions', 'dim_securities',
        'fact_holdings', 'fact_market_shares', 'fact_concentration_metrics',
        'fact_network_edges', 'fact_network_nodes', 'fact_institution_systemic_weight']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS read_authenticated ON %I', t);
        EXECUTE format('CREATE POLICY read_authenticated ON %I FOR SELECT TO authenticated USING (true)', t);
        EXECUTE format('DROP POLICY IF EXISTS read_powerbi ON %I', t);
        EXECUTE format('CREATE POLICY read_powerbi ON %I FOR SELECT TO powerbi_reader USING (true)', t);
    END LOOP;
END $$;