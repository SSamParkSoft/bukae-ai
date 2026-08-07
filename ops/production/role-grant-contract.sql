-- Run once per Temporal database after role/database bootstrap.
-- Passwords, role creation, and database creation are deliberately outside
-- this current-database-only contract.
REVOKE CREATE ON SCHEMA public FROM temporal_runtime;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO temporal_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO temporal_runtime;
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO temporal_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE temporal_schema_admin IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO temporal_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE temporal_schema_admin IN SCHEMA public
  GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO temporal_runtime;
DO $$
DECLARE
  bad bigint;
BEGIN
  IF (SELECT datdba FROM pg_database WHERE datname = current_database())
     <> 'temporal_schema_admin'::regrole THEN
    RAISE EXCEPTION 'database owner is not temporal_schema_admin';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname = 'temporal_runtime'
      AND rolcanlogin AND NOT rolsuper AND NOT rolcreatedb
      AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls
      AND NOT rolinherit
  ) THEN
    RAISE EXCEPTION 'temporal_runtime attributes invalid';
  END IF;
  IF has_database_privilege('temporal_runtime', current_database(), 'CREATE')
     OR has_schema_privilege('temporal_runtime', 'public', 'CREATE') THEN
    RAISE EXCEPTION 'temporal_runtime has DDL privilege';
  END IF;
  SELECT count(*) INTO bad
  FROM pg_class c
  WHERE c.relnamespace = 'public'::regnamespace
    AND c.relowner = 'temporal_runtime'::regrole;
  IF bad <> 0 THEN RAISE EXCEPTION 'temporal_runtime owns objects'; END IF;
  SELECT count(*) INTO bad
  FROM pg_namespace n
  WHERE n.nspowner = 'temporal_runtime'::regrole;
  IF bad <> 0 THEN RAISE EXCEPTION 'temporal_runtime owns schemas'; END IF;
  SELECT count(*) INTO bad
  FROM pg_class c
  WHERE c.relnamespace = 'public'::regnamespace
    AND c.relkind IN ('r','p','S')
    AND NOT has_table_privilege('temporal_runtime', c.oid, 'SELECT');
  IF bad <> 0 THEN RAISE EXCEPTION 'temporal_runtime missing SELECT'; END IF;
  SELECT count(*) INTO bad
  FROM pg_class c
  WHERE c.relnamespace = 'public'::regnamespace
    AND c.relkind IN ('r','p')
    AND NOT (has_table_privilege('temporal_runtime', c.oid, 'INSERT')
      AND has_table_privilege('temporal_runtime', c.oid, 'UPDATE')
      AND has_table_privilege('temporal_runtime', c.oid, 'DELETE'));
  IF bad <> 0 THEN RAISE EXCEPTION 'temporal_runtime missing DML'; END IF;
  SELECT count(*) INTO bad
  FROM pg_class c
  WHERE c.relnamespace = 'public'::regnamespace
    AND c.relkind = 'S'
    AND NOT (has_sequence_privilege('temporal_runtime', c.oid, 'USAGE')
      AND has_sequence_privilege('temporal_runtime', c.oid, 'SELECT')
      AND has_sequence_privilege('temporal_runtime', c.oid, 'UPDATE'));
  IF bad <> 0 THEN RAISE EXCEPTION 'temporal_runtime missing sequence privileges'; END IF;
END $$;
