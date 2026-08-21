"""
Settings for the test suite.

Inherits production so the tests exercise the real middleware stack —
including CsrfViewMiddleware and WhiteNoise — rather than a softer
configuration that would let production-only breakage through.
"""

from .base import BASE_DIR  # noqa
from .base import INSTALLED_APPS  # noqa
from .production import *  # noqa

SECRET_KEY = "test"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": str(BASE_DIR.parent / "test.sqlite3"),
    },
}

INSTALLED_APPS.append("tollered.apps.sync_old")
DATABASE_ROUTERS = ["tollered.apps.sync_old.router.SyncRouter"]

EMAIL_CONFIRM_SALT = "test"

# Keep sent mail in memory so tests can assert on it instead of writing to
# stdout. Production uses Resend SMTP.
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# Production compiles the stylesheet ahead of time with `manage.py compress`,
# and then refuses to render any page whose {% compress %} block is missing
# from the offline manifest. The test run has no such manifest, so leaving
# this on made every single page-rendering test fail with
# OfflineGenerationError. Compile on demand instead.
COMPRESS_ENABLED = False
COMPRESS_OFFLINE = False

# Production serves over HTTPS behind Caddy; the test client speaks plain
# HTTP, and a Secure cookie would simply never be set, breaking every
# session-based login.
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

# The site ships one language. Testing under "en" would exercise a
# configuration that does not exist in production and would quietly mask
# missing translations.
LANGUAGE_CODE = "sv"

# The front page wraps its body in {% cache 300 tollered_index ... %}.
# Production uses the database cache; in tests that persists across cases in a
# single run, so one test's empty calendar gets served to the next. In-memory
# plus the cache-clearing fixture in conftest keeps cases independent.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "tollered-tests",
    }
}

THUMBNAIL_KVSTORE = "sorl.thumbnail.kvstores.dbm_kvstore.KVStore"

# The sphere middleware resolves a default sphere per request; tests do not
# always create one first.
IS_CI_TEST = True

# No admin error mail during tests.
ADMINS = MANAGERS = []

# Rate limiting is exercised deliberately in test_security.py; everywhere else
# it just makes tests order-dependent. Individual tests re-enable it.
RATELIMIT_ENABLE = True
