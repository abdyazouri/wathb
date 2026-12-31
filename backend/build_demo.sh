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
# The sample placement programme (docs/PLACEMENTS.md, phase 9): only while the service has PLACEMENTS_ENABLED=true;
# the command itself refuses to run otherwise, so the build stays green with placements off.
case "${PLACEMENTS_ENABLED:-}" in
  [Tt][Rr][Uu][Ee]|1|[Yy][Ee][Ss]) python manage.py seed_placement_demo ;;
  *) echo "PLACEMENTS_ENABLED is off: the sample placement programme is not seeded." ;;
esac
