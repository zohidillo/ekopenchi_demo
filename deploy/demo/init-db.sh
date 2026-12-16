#!/bin/sh
set -eu
psql --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set demo_password="$ERP_DEMO_APP_PASSWORD" <<'SQL'
CREATE ROLE ekopen_portfolio_demo LOGIN PASSWORD :'demo_password';
ALTER DATABASE ekopen_portfolio_demo OWNER TO ekopen_portfolio_demo;
COMMENT ON DATABASE ekopen_portfolio_demo IS 'ekopen:portfolio:isolated:v1';
SQL
