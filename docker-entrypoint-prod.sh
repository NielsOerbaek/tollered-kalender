#!/bin/sh
set -e

export PYTHONPATH="/app/src:$PYTHONPATH"
export DJANGO_SETTINGS_MODULE="${DJANGO_SETTINGS_MODULE:-tollered.settings.default}"

# WAL gives readers a much better time while someone is submitting an event.
# It is a persistent property of the file, so setting it once is enough.
echo "==> sqlite WAL"
python - <<'EOF'
import os
import sqlite3

path = "/data/db.sqlite3"
if not os.path.exists(os.path.dirname(path)):
    raise SystemExit(0)
with sqlite3.connect(path) as conn:
    mode = conn.execute("PRAGMA journal_mode=WAL;").fetchone()[0]
    print("journal_mode =", mode)
EOF

echo "==> migrate"
python manage.py migrate --noinput

echo "==> cache table"
python manage.py createcachetable

echo "==> collectstatic"
python manage.py collectstatic --noinput --clear

# Offline compression: compiles application.scss and writes the manifest before
# gunicorn boots, so WhiteNoise sees the built CSS when it scans STATIC_ROOT.
echo "==> compress"
python manage.py compress --force

echo "==> starting: $*"
exec "$@"
