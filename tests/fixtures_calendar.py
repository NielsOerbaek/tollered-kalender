from datetime import timedelta

import pytest
from tollered.apps.calendar import models
from tollered.apps.calendar import utils


@pytest.fixture
def default_sphere(transactional_db, single_user):
    models.Sphere._cached_default = None
    models.Sphere.objects.create(
        default=True,
        hidden=False,
        name="Test Sphere",
    )
    sphere = models.Sphere.get_default()
    yield sphere


@pytest.fixture
def default_sphere_notifications(transactional_db, single_user, default_sphere):
    default_sphere.admins.add(single_user)
    yield
    default_sphere.admins.remove(single_user)


@pytest.fixture
def single_event(transactional_db, default_sphere, single_user):
    start = utils.get_now() + timedelta(days=14)
    end = start + timedelta(hours=2)
    event = models.Event.objects.create(
        name="Test event",
        short_description="A short description",
        description="A longer description",
        venue_name="The Place",
        owner_user=single_user,
        origin_sphere=default_sphere,
    )
    event.spheres.add(default_sphere)
    models.EventTime.objects.create(
        event=event,
        start=start,
        end=end,
    )
    return event


@pytest.fixture
def single_event_3_weeks_past(transactional_db, default_sphere):
    """
    Creates an event that takes place 3 weeks in the past
    """
    models.Sphere._cached_default = None
    start = utils.get_now() - timedelta(days=21)
    start = start.replace(hour=18, minute=0)
    end = start + timedelta(hours=2)
    event = models.Event.objects.create(
        name="Test event",
        short_description="A short description",
        description="A longer description",
        venue_name="The Place",
        origin_sphere=default_sphere,
    )
    event.spheres.add(default_sphere)
    models.EventTime.objects.create(
        event=event,
        start=start,
        end=end,
    )
    return event


@pytest.fixture
def categories(db):
    """
    The taggit tags behind the front page's filter chips.

    Created through Tag directly rather than through Event.tags.add(name),
    because taggit matches on *name*: adding a slug as a string would silently
    create a second tag whose own slug gets a numeric suffix.
    """
    from django.conf import settings
    from taggit.models import Tag

    tags = {}
    for slug, name in settings.TOLLERED_CATEGORIES:
        tags[slug] = Tag.objects.create(slug=slug, name=name)
    return tags


@pytest.fixture
def event_factory(transactional_db, default_sphere):
    """Build an event at an arbitrary offset from now, optionally categorised."""
    from taggit.models import Tag

    def _make(
        name="An event",
        days=1,
        hour=18,
        duration_hours=2,
        category=None,
        published=True,
        venue_name="Bygdegården",
        owner_user=None,
        host=None,
    ):
        start = (utils.get_now() + timedelta(days=days)).replace(
            hour=hour, minute=0, second=0, microsecond=0
        )
        event = models.Event.objects.create(
            name=name,
            description="Beskrivning av {}".format(name),
            venue_name=venue_name,
            origin_sphere=default_sphere,
            published=published,
            owner_user=owner_user,
            host=host,
        )
        event.spheres.add(default_sphere)
        if category:
            event.tags.add(Tag.objects.get(slug=category))
        models.EventTime.objects.create(
            event=event,
            start=start,
            end=start + timedelta(hours=duration_hours) if duration_hours else None,
        )
        return event

    return _make
