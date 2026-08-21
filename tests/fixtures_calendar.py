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
