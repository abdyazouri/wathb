#!/bin/bash
# Runs one Django management command against the PRODUCTION database from this Mac, e.g.
#   bash scripts/prod_manage.sh create_review_accounts --business-phone 0599… --worker-phone 0599…
#   bash scripts/prod_manage.sh create_tester_accounts --count 14
# The External Database URL (Render → the Postgres database → Connect → External) is typed at a hidden
# prompt. It is never saved, printed or passed on the command line. Run it in your own Terminal window
# when the command prints secrets (create_review_accounts and create_tester_accounts print the
# passwords once).
set -euo pipefail
cd "$(dirname "$0")/../backend"
[ $# -gt 0 ] || { echo "Usage: bash scripts/prod_manage.sh <command> [options]"; exit 1; }
read -r -s -p "External Database URL (hidden): " WATHB_DB_URL
echo
[ -n "$WATHB_DB_URL" ] || { echo "No URL entered."; exit 1; }
export WATHB_DB_URL
# Render's external connections need SSL (PGSSLMODE=disable only for a local test database).
PGSSLMODE="${PGSSLMODE:-require}" DJANGO_SETTINGS_MODULE=yawmiyati.settings.base .venv/bin/python - "$@" <<'PY'
import os
import sys
from urllib.parse import unquote, urlparse

url = urlparse(os.environ.pop("WATHB_DB_URL"))
os.environ.update(DB_NAME=url.path.lstrip("/"), DB_USER=unquote(url.username or ""),
                  DB_PASSWORD=unquote(url.password or ""), DB_HOST=url.hostname or "", DB_PORT=str(url.port or 5432))
from django.core.management import execute_from_command_line

execute_from_command_line(["manage.py"] + sys.argv[1:])
PY
