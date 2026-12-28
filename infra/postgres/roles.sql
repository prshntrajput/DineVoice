-- The two users our code logs in with. Postgres runs this file once, for a new database volume.
-- The "dev" passwords are only for your own computer. In production, make these users by hand
-- with strong passwords before the first migration.
--
-- For a volume that already exists:
--   docker compose -f infra/docker-compose.yml exec -T postgres \
--     psql -U dinevoice_owner -d dinevoice < infra/postgres/roles.sql

DO $$
BEGIN
  -- API and worker. Row Level Security shows this user one restaurant at a time.
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_user') THEN
    CREATE ROLE app_user LOGIN PASSWORD 'dev';
  END IF;

  -- Only for finding stuck jobs, because that must look at all restaurants.
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_sweeper') THEN
    CREATE ROLE app_sweeper LOGIN PASSWORD 'dev' BYPASSRLS;
  END IF;
END $$;
