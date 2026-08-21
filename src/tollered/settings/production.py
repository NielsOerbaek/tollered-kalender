import os

from .base import *  # noqa
from .base import LOGGING  # noqa: F401
from .base import MIDDLEWARE  # noqa: F401

# Who receives Django's 500-error mail. Kept out of the source because this
# repository is public and a bare address in a public repo is scraper food —
# set DJANGO_ADMIN_EMAIL in .env instead. Empty means no error mail is sent.
_admin_email = os.environ.get("DJANGO_ADMIN_EMAIL", "").strip()
MANAGERS = ADMINS = [("Tollereds kalender", _admin_email)] if _admin_email else []

# Django emails ADMINS on every unhandled 500. Keep that — it is how we found
# out about the first one — but gate it behind a boot window so a rebuild
# cannot page anyone for a request that hit a half-warmed worker. Console
# logging is untouched, so nothing disappears from `docker logs`.
LOGGING["filters"]["skip_deploy_window"] = {
    "()": "tollered.log_filters.SkipDeployWindow",
}
LOGGING["handlers"]["mail_admins"]["filters"] = [
    "require_debug_false",
    "skip_deploy_window",
]

DEFAULT_FROM_EMAIL = "noreply@tollered.raakode.dk"
SERVER_EMAIL = "noreply@tollered.raakode.dk"

# For email, you wanna put something like this in production env's
# settings.local:
"""
EMAIL_HOST = config.get('mail', 'host')
EMAIL_PORT = config.get('mail', 'port')
EMAIL_HOST_USER = config.get('mail', 'user')
EMAIL_HOST_PASSWORD = config.get('mail', 'password')
EMAIL_USE_TLS = config.getboolean('mail', 'tls')
EMAIL_USE_SSL = config.getboolean('mail', 'ssl')
"""

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "cache_tollered_default",
    }
}

# Static files are served by the app itself rather than by Caddy, so the
# container stays the single unit of deployment. WhiteNoise must sit directly
# after SecurityMiddleware.
MIDDLEWARE = (
    MIDDLEWARE[:1] + ["whitenoise.middleware.WhiteNoiseMiddleware"] + MIDDLEWARE[1:]
)

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

# django-compressor runs at build/startup instead of on the first request, so
# WhiteNoise has the compiled CSS in hand when it scans STATIC_ROOT.
COMPRESS_ENABLED = True
COMPRESS_OFFLINE = True

# Caddy terminates TLS and forwards over HTTP.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
