#!/usr/bin/env bash
# Cut the calendar over from tollered.raakode.dk to tollered.nu.
#
# Run one step at a time and read the output before the next. Nothing here is
# idempotent-by-magic: each step backs up what it replaces.
#
#   sudo bash switch-to-tollered-nu.sh check     # DNS: is it safe to start?
#   sudo bash switch-to-tollered-nu.sh django    # ALLOWED_HOSTS + rebuild
#   sudo bash switch-to-tollered-nu.sh site      # the django_site row (og:url)
#   sudo bash switch-to-tollered-nu.sh caddy     # serve tollered.nu, 301 the rest
#   sudo bash switch-to-tollered-nu.sh verify
#   sudo bash switch-to-tollered-nu.sh rollback-caddy
#
# ORDER MATTERS. Django must accept the new Host *before* Caddy sends traffic
# there, or tollered.nu answers 400. Both old and new hosts are allowed through
# the middle of the cutover, so the live site never stops working.

set -euo pipefail

IP4=89.167.55.197
IP6=2a01:4f9:c014:4b63::1
CANON=tollered.nu
OTHERS=(handeritollered.se xn--hnderitollered-5hb.se)
STAMP=$(date +%Y%m%d-%H%M%S)

say() { printf '\n== %s\n' "$*"; }

case "${1:-}" in

check)
  say "DNS -- every zone must already point here before anything else runs"
  fail=0
  for d in "$CANON" "${OTHERS[@]}"; do
    a=$(dig +short A "$d" | tr '\n' ' ')
    aaaa=$(dig +short AAAA "$d" | tr '\n' ' ')
    printf '  %-30s A=%-18s AAAA=%s\n' "$d" "$a" "$aaaa"
    [[ "$a" == *"$IP4"* ]] || { echo "     ^ not pointed at $IP4 yet"; fail=1; }
  done
  say "CAA (must be empty, or name letsencrypt.org)"
  for d in "$CANON" "${OTHERS[@]}"; do printf '  %-30s %s\n' "$d" "$(dig +short CAA "$d" | tr '\n' ' ')"; done
  if [[ $fail -eq 1 ]]; then
    echo; echo "STOP: finish the Strato A/AAAA records first. Running 'caddy' now"
    echo "would 301 the live site to a domain that still shows a parking page."
    exit 1
  fi
  say "DNS looks good -- safe to continue with 'django'"
  ;;

django)
  cd /opt/tollered
  [[ -f src/tollered/settings/local.py.new ]] || { echo "local.py.new missing"; exit 1; }
  say "backing up local.py -> local.py.bak-$STAMP"
  cp -a src/tollered/settings/local.py "src/tollered/settings/local.py.bak-$STAMP"
  cp -a src/tollered/settings/local.py.new src/tollered/settings/local.py
  say "local.py is baked into the image by 'COPY . .', so this needs a rebuild"
  docker compose -f docker-compose.prod.yml up -d --build
  say "waiting for the healthcheck"
  for i in $(seq 1 30); do
    s=$(docker inspect -f '{{.State.Health.Status}}' tollered-web 2>/dev/null || echo unknown)
    [[ "$s" == healthy ]] && { echo "  healthy"; break; }
    sleep 5
  done
  docker exec tollered-web python manage.py shell -c \
    "from django.conf import settings; print('ALLOWED_HOSTS =', settings.ALLOWED_HOSTS)"
  say "old host must still work at this point:"
  curl -s -o /dev/null -w '  tollered.raakode.dk -> %{http_code}\n' https://tollered.raakode.dk/
  ;;

site)
  say "django_site row -- base.html builds og:url/og:image from request.site.domain"
  docker exec tollered-web python manage.py shell -c "
from django.contrib.sites.models import Site
s = Site.objects.get(pk=1)
print('was:', s.domain, '|', s.name)
s.domain = '$CANON'
s.save()
print('now:', Site.objects.get(pk=1).domain)
"
  echo "  (lives in the mounted /data/db.sqlite3, so it survives rebuilds)"
  # Site.objects.get_current() memoises into a module-level SITE_CACHE dict, per
  # process. Changing the row from a separate `manage.py shell` leaves every
  # running gunicorn worker holding whatever it cached first, so og:url flaps
  # between the old and new domain depending on which worker answers. There is
  # no way to clear another process's cache from out here -- restart them.
  say "restarting so all 3 workers drop their cached Site object"
  docker compose -f docker-compose.prod.yml restart
  for i in $(seq 1 30); do
    st=$(docker inspect -f '{{.State.Health.Status}}' tollered-web 2>/dev/null || echo unknown)
    [[ "$st" == healthy ]] && { echo "  healthy"; break; }
    sleep 5
  done
  ;;

caddy)
  cd /opt/caddy
  [[ -f Caddyfile.new ]] || { echo "Caddyfile.new missing"; exit 1; }
  say "validating the staged config"
  docker exec -i caddy-caddy-1 caddy validate --adapter caddyfile --config /dev/stdin < Caddyfile.new
  say "backing up Caddyfile -> Caddyfile.bak-pre-tollered-nu-$STAMP"
  cp -a Caddyfile "Caddyfile.bak-pre-tollered-nu-$STAMP"
  cp -a Caddyfile.new Caddyfile
  say "reloading (no restart, no dropped connections)"
  docker exec -w /etc/caddy caddy-caddy-1 caddy reload --config /etc/caddy/Caddyfile
  say "Caddy now fetches certificates for 6 names; give it a minute, then 'verify'"
  echo "  watch it:  sudo docker logs -f --tail 40 caddy-caddy-1"
  ;;

verify)
  say "canonical host serves the calendar"
  curl -s -o /dev/null -w "  https://$CANON -> %{http_code}\n" "https://$CANON/" || true
  say "everything else 301s to it, path preserved"
  for d in "www.$CANON" "${OTHERS[@]}" "www.handeritollered.se" \
           "www.xn--hnderitollered-5hb.se" tollered.raakode.dk; do
    printf '  %-32s ' "$d"
    curl -s -o /dev/null -w '%{http_code} -> %{redirect_url}\n' "https://$d/event/12/" || echo "(failed)"
  done
  say "certificates"
  for d in "$CANON" "${OTHERS[@]}"; do
    printf '  %-30s ' "$d"
    timeout 10 openssl s_client -connect "$d:443" -servername "$d" </dev/null 2>/dev/null \
      | openssl x509 -noout -subject -enddate 2>/dev/null | tr '\n' ' ' || echo "(no cert yet)"
    echo
  done
  say "link previews should now advertise the new domain"
  curl -s "https://$CANON/" | grep -E 'og:url|og:image' | head -3
  ;;

rollback-caddy)
  cd /opt/caddy
  last=$(ls -1t Caddyfile.bak-pre-tollered-nu-* 2>/dev/null | head -1)
  [[ -n "$last" ]] || { echo "no pre-switch backup found"; exit 1; }
  say "restoring $last"
  cp -a "$last" Caddyfile
  docker exec -w /etc/caddy caddy-caddy-1 caddy reload --config /etc/caddy/Caddyfile
  echo "  tollered.raakode.dk serves the app again. Django keeps accepting both"
  echo "  hosts, so nothing else needs undoing."
  ;;

*)
  sed -n '2,20p' "$0"; exit 1 ;;
esac
