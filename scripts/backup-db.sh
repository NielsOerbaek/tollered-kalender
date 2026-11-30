#!/usr/bin/env bash
#
# Nightly snapshot of the calendar database into /opt/tollered/backups.
#
# Not a cp. The database runs in WAL mode, so the main file on disk can be
# missing commits that are still sitting in the -wal, and copying it while
# gunicorn is writing can produce a file that is torn or simply out of date.
# sqlite3's backup API takes a consistent snapshot of a live database, which
# is the whole reason it exists.
#
# Runs in a throwaway container rather than `docker exec` into the running
# one, so a backup can still be taken when the app is down or crash-looping
# -- which is exactly when it is wanted.

set -euo pipefail

DATA=/opt/tollered/data
DEST=/opt/tollered/backups
IMAGE=tollered-web:latest
KEEP_DAYS=14
STAMP=$(date -u +%Y-%m-%dT%H-%M-%S)
NAME="tollered-${STAMP}.sqlite"

mkdir -p "$DEST"

docker run --rm -i --user root \
  -v "$DATA":/data \
  -v "$DEST":/backups \
  --entrypoint python "$IMAGE" - "$NAME" <<'PY'
import sqlite3, sys, os

name = sys.argv[1]
dest = "/backups/" + name

if not os.access("/backups", os.W_OK):
    raise SystemExit("cannot write to /backups -- check ownership of "
                     "/opt/tollered/backups (the container runs as root here "
                     "precisely so the app user cannot touch its own backups)")

src = sqlite3.connect("file:/data/db.sqlite3?mode=ro", uri=True)
out = sqlite3.connect(dest)
with out:
    src.backup(out)          # consistent even while the app is writing
out.close(); src.close()

# A backup nobody has opened is a guess. Check it is a readable database and
# that it carries the rows it should before anything is pruned on its behalf.
chk = sqlite3.connect(dest)
ok = chk.execute("PRAGMA integrity_check").fetchone()[0]
if ok != "ok":
    chk.close(); os.remove(dest)
    raise SystemExit("integrity_check failed: %s" % ok)
events = chk.execute("SELECT count(*) FROM calendar_event").fetchone()[0]
users = chk.execute("SELECT count(*) FROM users_user").fetchone()[0]
chk.close()
print("%s  %.1f MB  events=%s users=%s" % (
    name, os.path.getsize(dest) / 1048576, events, users))
PY

# Prune only after a good snapshot exists, so a run that fails never costs
# us the history as well.
find "$DEST" -name 'tollered-*.sqlite' -type f -mtime "+${KEEP_DAYS}" -print -delete

echo "kept: $(find "$DEST" -name 'tollered-*.sqlite' -type f | wc -l) snapshots"
