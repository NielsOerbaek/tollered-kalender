"""
Sphere behaviour.

Spec:
  - Saving a sphere with default=True demotes every other default, so exactly
    one default exists at a time.
  - delete() actually deletes. Upstream overrode it without calling
    super().delete(), so it silently did nothing and returned None; that is
    what this module mainly guards.
  - delete() refuses to remove the default sphere while others exist, because
    something must remain default.
  - Deleting the *last* sphere is allowed — there is no other to promote.
  - get_by_id_or_default_cached falls back to the default for an unknown id.
"""

import pytest
from django.db.models import ProtectedError
from tollered.apps.calendar.models import Sphere


@pytest.fixture(autouse=True)
def _clear_sphere_cache():
    """Sphere caches the default on the class and in the cache framework."""
    from django.core.cache import cache

    Sphere._cached_default = None
    cache.delete("tollered_all_spheres")
    Sphere.get_by_id_or_default_cached.cache_clear()
    yield
    Sphere._cached_default = None
    cache.delete("tollered_all_spheres")
    Sphere.get_by_id_or_default_cached.cache_clear()


@pytest.mark.django_db
def test_only_one_sphere_can_be_default():
    first = Sphere.objects.create(name="Tollered", default=True)
    second = Sphere.objects.create(name="Floda", default=True)

    first.refresh_from_db()
    assert not first.default, "creating a new default must demote the old one"
    assert second.default
    assert Sphere.objects.filter(default=True).count() == 1


@pytest.mark.django_db
def test_delete_actually_deletes():
    """Upstream's delete() never called super(); it returned None and kept the row."""
    Sphere.objects.create(name="Tollered", default=True)
    doomed = Sphere.objects.create(name="Aarhus")

    doomed.delete()

    assert not Sphere.objects.filter(pk=doomed.pk).exists()


@pytest.mark.django_db
def test_cannot_delete_the_default_while_others_exist():
    default = Sphere.objects.create(name="Tollered", default=True)
    Sphere.objects.create(name="Aarhus")

    with pytest.raises(ProtectedError):
        default.delete()

    assert Sphere.objects.filter(pk=default.pk).exists()


@pytest.mark.django_db
def test_can_delete_the_last_sphere():
    """Nothing else needs promoting, so the guard must not fire.

    Note the clear-out first: upstream ships data migrations that seed
    Everywhere/Copenhagen/Aarhus, and pytest.ini runs with --migrations, so a
    fresh test database is not empty.
    """
    only = Sphere.objects.create(name="Tollered", default=True)
    Sphere.objects.exclude(pk=only.pk).delete()
    assert Sphere.objects.count() == 1

    only.delete()

    assert Sphere.objects.count() == 0


@pytest.mark.django_db
def test_unknown_sphere_id_falls_back_to_default():
    default = Sphere.objects.create(name="Tollered", default=True)

    assert Sphere.get_by_id_or_default_cached(sphere_id=999999) == default
    assert Sphere.get_by_id_or_default_cached(sphere_id=None) == default


@pytest.mark.django_db
def test_slug_is_generated_from_the_name():
    sphere = Sphere.objects.create(name="Tollered och Skallsjö", default=True)
    assert sphere.slug
    assert " " not in sphere.slug
