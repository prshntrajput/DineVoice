-- The two users our code logs in with. Postgres runs this file once, for a new database volume.
-- Their passwords come from the environment. On your own computer they are simply "dev".
--
-- For a volume that already exists (it adds only a user that is missing):
--   docker compose -f infra/docker-compose.yml exec -T postgres \
--     psql -U dinevoice_owner -d dinevoice < infra/postgres/roles.sql

\set ON_ERROR_STOP on
\getenv app_password APP_USER_PASSWORD
\getenv sweeper_password APP_SWEEPER_PASSWORD

-- API and worker. Row Level Security shows this user one restaurant at a time.
SELECT format('CREATE ROLE app_user LOGIN PASSWORD %L', :'app_password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_user') \gexec

-- Only for finding stuck jobs, because that must look at all restaurants.
SELECT format('CREATE ROLE app_sweeper LOGIN PASSWORD %L BYPASSRLS', :'sweeper_password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_sweeper') \gexec
