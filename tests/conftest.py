import pathlib
import subprocess

import pytest
from django.core.cache import cache


def _compile_messages():
    """
    Compile the Swedish catalogue before any test touches a translated string.

    Done at conftest import — not in a fixture — because Django caches a
    catalogue the first time it is used, and a fixture can run after that has
    already happened. .mo files are not in git (production builds them into
    the image), so without this the whole suite runs untranslated: every
    string falls back to its English msgid, assertions on Swedish text fail,
    and, worse, a translation regression could never be caught.
    """
    pkg = pathlib.Path(__file__).resolve().parent.parent / "src" / "tollered"
    po = pkg / "locale" / "sv" / "LC_MESSAGES" / "django.po"
    mo = pkg / "locale" / "sv" / "LC_MESSAGES" / "django.mo"
    if not po.exists():
        return
    if mo.exists() and mo.stat().st_mtime >= po.stat().st_mtime:
        return
    subprocess.run(
        ["django-admin", "compilemessages", "-l", "sv"],
        cwd=pkg,
        check=True,
        capture_output=True,
    )
    # Drop anything Django already cached, so the fresh catalogue is used.
    # Only _translations and _default are stable across Django versions;
    # trans_real.local() does not exist here.
    from django.conf import settings
    from django.utils import translation
    from django.utils.translation import trans_real

    trans_real._translations.clear()
    trans_real._default = None
    translation.activate(settings.LANGUAGE_CODE)


_compile_messages()

from .fixtures_calendar import *  # noqa
from .fixtures_users import *  # noqa


@pytest.fixture(autouse=True)
def _clear_caches():
    """
    Keep cases independent.

    Two things outlive a single test otherwise: the template fragment cache
    (the front page caches its whole body for 300s) and Sphere's in-process
    memoisation of the default sphere. Both have produced tests that pass
    alone and fail in a suite.
    """
    from tollered.apps.calendar.models import Sphere

    cache.clear()
    Sphere._cached_default = None
    Sphere.get_by_id_or_default_cached.cache_clear()
    yield
    cache.clear()
    Sphere._cached_default = None
    Sphere.get_by_id_or_default_cached.cache_clear()
