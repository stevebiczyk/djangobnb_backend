#!/bin/sh
set -eu
# Compose waits for database health. Migrations are reviewed before deployment.
exec "$@"
