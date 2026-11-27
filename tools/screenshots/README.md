# Screenshots for the handbook

The images in `src/tollered/static/img/manual/` are taken from a
throwaway instance, never from the live calendar. A handbook should not risk
showing who invited whom to which group, and the live database has real
villagers' events in it.

## Running it

```sh
mkdir -p /opt/tollered-demo/data && chmod 777 /opt/tollered-demo/data
cd /opt/tollered-demo
docker compose -f docker-compose.demo.yml up -d
docker exec tollered-demo python manage.py tollered_seed --domain 127.0.0.1:8001
docker exec tollered-demo python manage.py tollered_demo
```

That gives a seeded instance on `http://127.0.0.1:8001`, bound to localhost
only — it is not on the proxy network and has no Caddy entry, so it is not
reachable from outside the machine. `localhost` and `127.0.0.1` are already in
ALLOWED_HOSTS, so it needs no settings of its own.

Signed-in pages need a session, and the demo deliberately runs without a
Resend key, so it cannot mail a login code. Mint one directly instead:

```sh
docker exec tollered-demo python manage.py shell -c "
from django.contrib.auth import login, get_backends
from django.contrib.sessions.backends.db import SessionStore
from django.test import RequestFactory
from tollered.apps.users.models import User, Group
u,_ = User.objects.get_or_create(email='anna@example.org', defaults={'nick':'Anna'})
g,_ = Group.objects.get_or_create(name='Tollereds byalag'); g.members.add(u)
req = RequestFactory().get('/'); req.session = SessionStore()
b = get_backends()[0]; u.backend = b.__class__.__module__ + '.' + b.__class__.__name__
login(req, u); req.session.save(); print(req.session.session_key)"
```

Then shoot. Any image with Playwright's chromium will do:

```sh
docker run --rm --network host \
  -v $PWD/shoot.cjs:/app/shoot.cjs:ro -v /opt/tollered-demo/shots:/shots -w /app \
  -e BASE=http://127.0.0.1:8001 -e SESSION_COOKIE=<key> \
  -e EVENT_URL=/event/<slug>/<pk>/ \
  --entrypoint node <image-with-playwright> /app/shoot.cjs
```

The script refuses to save a page that answered non-200, or that bounced an
authenticated shot to the login form — a login page filed as "Mina händelser"
is worse than a missing file, because nobody notices.

Shots go in at 2x. Halve them before committing; at 2x the sixteen come to
2.9 MB, and this repository is public:

```sh
docker run --rm -v /opt/tollered-demo/shots:/in:ro \
  -v $PWD/../../src/tollered/static/img/manual:/out \
  --entrypoint python tollered-web:latest -c "
from PIL import Image; import os, glob
for p in sorted(glob.glob('/in/*.png')):
    im = Image.open(p).convert('RGB')
    im.resize((im.width//2, im.height//2), Image.LANCZOS).save(
        '/out/'+os.path.basename(p).replace('.png','.jpg'), 'JPEG',
        quality=82, optimize=True)"
```
