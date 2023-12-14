from datetime import timedelta

import pytest
from django_nyt.models import Settings
from django_nyt.utils import subscribe
from dukop.apps.calendar import models
from dukop.apps.calendar import notifications
from dukop.apps.calendar import utils


@pytest.fixture
def default_sphere(db, single_user):
    models.Sphere._cached_default = None
    sphere = models.Sphere.get_default()
    sphere.admins.add(single_user)
    return sphere


@pytest.fixture
def default_sphere_notifications(db, default_sphere):
    for admin in default_sphere.admins.all():
        subscribe(
            Settings.get_default_settings(admin),
            key=notifications.NOTIFICATION_EVENT_SPHERE_ADMIN_PUBLISHED.format(
                sphere_id=default_sphere.id
            ),
        )
        subscribe(
            Settings.get_default_settings(admin),
            key=notifications.NOTIFICATION_EVENT_SPHERE_ADMIN_UNLISTED.format(
                sphere_id=default_sphere.id
            ),
        )


@pytest.fixture
def single_event(db, default_sphere, single_user):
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
def single_event_3_weeks_past(db, default_sphere):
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
