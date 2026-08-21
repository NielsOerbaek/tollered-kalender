# Tollereds kalender

An open calendar for Tollered and Skallsjö, in Lerum municipality, Sweden.
Anyone in the village can post an event; volunteers read it over before it is
published. Live at **https://tollered.raakode.dk**.

---

## This is a fork of django-dukop

This project began as a fork of **[django-dukop](https://codeberg.org/dukop/django-dukop)**,
the software behind [dukop.dk](https://dukop.dk) — a collaborative calendar
built by and for activists in Copenhagen, Aarhus and elsewhere. All the hard
parts — the event model, recurrence handling, the moderation flow, iCal and RSS
feeds, passwordless email login — are their work, and the debt is a large one.

**Licence: GPL-3.0**, inherited from upstream and unchanged. See `LICENSE`.

### What diverged, and why

The fork is deliberate and permanent — it is **not** kept mergeable with
upstream. The Python package was renamed `dukop` → `tollered` throughout, so
merging upstream changes is no longer practical. That was a considered choice:
this instance serves one village, and carrying a multi-city platform's
abstractions had a real cost in confusion.

Substantive changes:

- **Restyled** to the "Tollereds kalender" design — a new design system
  (`src/tollered/static/css/_tokens.scss`) drives every surface. Self-hosted
  fonts, no CDN, no tracking.
- **Swedish only.** `LANGUAGE_CODE = "sv"`, a single-language URL scheme (no
  `/sv/` prefix), and a Swedish message catalogue. The Danish and Faroese
  catalogues were removed.
- **Single sphere.** Upstream's "spheres" (federated city calendars) are
  reduced to one. The concept still exists in the data model, but the UI never
  asks about it — `EventForm` fills it in when only one sphere exists.
- **Analytics removed.** Upstream's visit counter forced a session cookie on
  every anonymous reader. Reading the calendar now sets no cookies at all; see
  `/news/about/kakor/`.
- **Categories** (`TOLLERED_CATEGORIES` in settings) drive the front-page
  filter chips, backed by taggit tags.
- **Add-to-calendar** links for Google, Apple, Outlook, Office 365, Yahoo and
  plain `.ics`.
- **HTML email** for login codes and reminders, with the plain-text part kept.

### Bugs found in upstream

Worth reporting back to django-dukop if anyone has the appetite:

1. `CsrfViewMiddleware` is missing from `MIDDLEWARE`, so **no POST is ever
   CSRF-validated**. Every form already renders `{% csrf_token %}`; only the
   checking half is absent.
2. `EventForm.__init__` calls `self.fields["tags"].choices.append(tag, tag)` —
   `list.append()` takes one argument. Any logged-in user opening the edit form
   for an event with an unfeatured tag gets a `TypeError`.
3. `Sphere.delete()` is overridden without calling `super().delete()`, so
   deleting a sphere silently does nothing and returns `None`.

---

## Running it

Production is Docker Compose behind a shared Caddy reverse proxy.

```sh
docker compose -f docker-compose.prod.yml up -d --build
```

The source is baked into the image, so **code changes need a rebuild**.

### First run

```sh
docker compose -f docker-compose.prod.yml exec web python manage.py tollered_seed
```

Creates the sphere, points `django.contrib.sites` at the domain, creates the
category tags, and removes any unused spheres left over from upstream's data
migrations.

### Demo content

```sh
docker compose -f docker-compose.prod.yml exec web python manage.py tollered_demo
docker compose -f docker-compose.prod.yml exec web python manage.py tollered_demo --clear
```

Preview scaffolding only — clear it before real use.

### Configuration

| Where | What |
|---|---|
| `.env` | Secrets: `RESEND_API_KEY`, `DJANGO_FROM_EMAIL`. Gitignored, mode 600, read by compose at container start. |
| `src/tollered/settings/local.py` | Non-secret deployment settings. Gitignored; see `local.py.example`. |
| `/opt/tollered/data` | SQLite database and uploaded media — the only state worth backing up. |

Email goes through Resend over SMTP. Without `RESEND_API_KEY` the console
backend is used, and login codes appear in `docker logs`.

### Layout

```
src/tollered/
  apps/calendar/     events, times, recurrence, spheres, feeds
  apps/users/        passwordless login, groups, locations, API tokens
  apps/news/         about pages and news banners
  apps/utils/        form rendering helpers
  static/css/        _tokens.scss is the design system; application.scss the entrypoint
  templates/         site chrome (base.html)
```

App *labels* are unchanged from upstream (`calendar`, `users`, `news`,
`utils`), so database tables and migration history are untouched by the
package rename.
