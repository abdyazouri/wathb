#!/usr/bin/env bash
# Render build script for the isolated /org/ demo (service wathb-demo, never wathb-api2).
# Needs DJANGO_SETTINGS_MODULE=yawmiyati.settings.demo; production keeps using build.sh.
# The demo's SQLite file is created and seeded here, so every restart starts from the same data.
set -euo pipefail

cd "$(dirname "$0")"   # ensure we are in backend/

if [ "${DJANGO_SETTINGS_MODULE:-}" != "yawmiyati.settings.demo" ]; then
  echo "Refused: set DJANGO_SETTINGS_MODULE=yawmiyati.settings.demo for the demo build." >&2
  exit 1
fi

pip install --upgrade pip
pip install -r requirements.txt

python manage.py collectstatic --noinput
rm -f demo.sqlite3 demo.sqlite3-wal demo.sqlite3-shm
python manage.py migrate --noinput
python manage.py seed_org_demo
