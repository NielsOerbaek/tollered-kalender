from datetime import timedelta

import pytest
from django.core import mail
from django.core.management import call_command
from dukop.apps.calendar import models
from dukop.apps.calendar import utils

from .fixtures_calendar import default_sphere  # noqa
from .fixtures_users import single_user  # noqa


@pytest.mark.django_db()
def test_simple_event(default_sphere, single_user):  # noqa
    start = utils.get_now() + timedelta(days=14)
    end = start + timedelta(hours=2)
    event = models.Event.objects.create(
        name="Test event",
        short_description="A short description",
        description="A longer description",
        venue_name="The Place",
        owner_user=single_user,
        published=False,
    )
    event.spheres.add(default_sphere)
    models.EventTime.objects.create(
        event=event,
        start=start,
        end=end,
    )

    event.refresh_from_db()

    call_command("reminder_publish")

    first_message = mail.outbox[0]
    assert "Remember to publish" in first_message.subject

    mail.outbox = []

    event.published = True
    event.save()

    first_message = mail.outbox[0]
    assert "New event" in first_message.subject

    mail.outbox = []
    call_command("reminder_publish")
    assert len(mail.outbox) == 0


@pytest.mark.django_db()
def test_past_event_no_reminder(default_sphere, single_user):  # noqa
    """
    Test that we never remind users about events that they created in the past
    """
    start = utils.get_now() - timedelta(days=14)
    end = start + timedelta(hours=2)
    event = models.Event.objects.create(
        name="Test event",
        short_description="A short description",
        description="A longer description",
        venue_name="The Place",
        owner_user=single_user,
        published=False,
    )
    event.spheres.add(default_sphere)
    models.EventTime.objects.create(
        event=event,
        start=start,
        end=end,
    )

    event.refresh_from_db()

    call_command("reminder_publish")

    assert len(mail.outbox) == 0
