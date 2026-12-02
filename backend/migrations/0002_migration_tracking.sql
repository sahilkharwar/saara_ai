
-- Saara migration tracking
-- Migration: 0002_migration_tracking

CREATE TABLE IF NOT EXISTS public.schema_migrations (
    version VARCHAR(100) PRIMARY KEY,
    description VARCHAR(255) NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE public.schema_migrations IS
'Tracks SQL migrations applied to the Saara PostgreSQL database.';
