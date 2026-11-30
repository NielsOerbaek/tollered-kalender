# Nightly database snapshots

`scripts/backup-db.sh` writes a dated snapshot into `/opt/tollered/backups`
every night at 03:10 UTC, keeping 14 days. The VM itself is backed up
separately; this exists so a single bad migration or a mistaken admin action
can be undone without restoring a whole machine.

## Why not `cp`

The database runs in WAL mode. The main file on disk can be missing commits
that are still in the `-wal`, so copying it while gunicorn is writing gives a
snapshot that is torn or merely out of date. The script uses sqlite3's backup
API, which takes a consistent snapshot of a live database.

It runs in a throwaway container rather than `docker exec` into the running
one, so a snapshot can still be taken when the app is down or crash-looping —
which is exactly when it is wanted. That container runs as root so the
snapshots are root-owned: the application user cannot rewrite its own backups.

Every snapshot is checked before the pruning step runs — `PRAGMA
integrity_check` plus row counts — so a failed run never costs the history as
well as the night.

## Install

```sh
cp tools/backup/tollered-backup.{service,timer} /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now tollered-backup.timer
systemctl list-timers tollered-backup.timer
```

Run one by hand with `systemctl start tollered-backup.service`; output goes to
the journal (`journalctl -u tollered-backup.service`).

## Restoring

Snapshots are ordinary SQLite files. Stop the app, put one in place, start it:

```sh
docker compose -f docker-compose.prod.yml stop
cp backups/tollered-<stamp>.sqlite data/db.sqlite3
rm -f data/db.sqlite3-wal data/db.sqlite3-shm
chown 1000:1000 data/db.sqlite3
docker compose -f docker-compose.prod.yml start
```

To look inside one without restoring it, open it read-only. Note that on a
read-only mount SQLite still wants to create a `-shm` sidecar, so `mode=ro` is
not enough there and `immutable=1` is what works:

```sh
docker run --rm --user root -v $PWD/backups:/b:ro --entrypoint python \
  tollered-web:latest -c "import sqlite3; \
  c=sqlite3.connect('file:/b/<file>?immutable=1', uri=True); \
  print(c.execute('select count(*) from calendar_event').fetchone())"
```

The snapshots are gitignored, and must stay so: they hold real email
addresses, events and group memberships, and this repository is public.
