#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -v app_pw="$APP_PASSWORD" -v viewer_pw="$VIEWER_PASSWORD" <<'SQL'
CREATE ROLE grp_app LOGIN PASSWORD :'app_pw';
CREATE ROLE grp_viewer LOGIN PASSWORD :'viewer_pw';
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON DATABASE grp FROM PUBLIC;
GRANT CONNECT ON DATABASE grp TO grp_app, grp_viewer;
SQL
