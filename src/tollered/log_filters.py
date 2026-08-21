"""
Logging filters for the Tollered instance.
"""

import logging
import time

# Set when the worker process imports this module, i.e. at container start.
# Each gunicorn worker gets its own value, which is what we want.
_BOOT = time.monotonic()

# How long after boot to stay quiet. A rebuild swaps the image, runs migrations,
# collectstatic and compress, then starts gunicorn — requests arriving in the
# first moments can hit a half-warmed process. Ninety seconds covers that
# without hiding anything in steady state.
DEPLOY_QUIET_SECONDS = 90


class SkipDeployWindow(logging.Filter):
    """
    Suppress admin error mail for the first ``DEPLOY_QUIET_SECONDS`` after a
    worker starts.

    Deliberately time-based rather than exception-based: filtering on a
    specific exception class would mean guessing which failure is "transient",
    and a wrong guess silences a real defect forever. A boot window only ever
    hides errors in the seconds around a deploy, when a human is already
    watching the deploy itself.

    Errors are still written to the console handler regardless — this only
    gates the mail.
    """

    def filter(self, record):
        return (time.monotonic() - _BOOT) > DEPLOY_QUIET_SECONDS
