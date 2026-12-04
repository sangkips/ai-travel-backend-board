#!/bin/bash
# Runs once, when the Postgres volume is first created (docker-entrypoint-initdb.d), after the PostGIS
# image's own 10_postgis.sh. Creates every database in POSTGRES_MULTIPLE_DATABASES (comma-separated)
# that doesn't exist yet, each with the same extensions 10_postgis.sh gives the default database (the
# migrations expect PostGIS). No secrets in here; the user and the list come from the container's
# environment (docker-compose.yml). No `set -u`: if this file lost its exec bit the entrypoint would
# source it, and -u would then apply to the rest of the entrypoint.
set -e

for db in $(echo "${POSTGRES_MULTIPLE_DATABASES:-}" | tr ',' ' '); do
    echo "Creating database '$db' (if missing) with PostGIS"
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres -v db="$db" <<-'EOSQL'
		SELECT format('CREATE DATABASE %I', :'db')
		WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'db')\gexec
	EOSQL
    for extension in postgis postgis_topology fuzzystrmatch postgis_tiger_geocoder; do
        psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" -c "CREATE EXTENSION IF NOT EXISTS $extension"
    done
done
