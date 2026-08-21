import re
from datetime import timedelta

import pytest
from django.core import mail
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from tollered.apps.calendar import models
from tollered.apps.calendar import utils


@pytest.mark.django_db()
def test_simple_event(
    default_sphere,
    single_user,
    default_sphere_notifications,  # noqa
):
    start = utils.get_now() + timedelta(days=14)
    end = start + timedelta(hours=2)
    event = models.Event.objects.create(
        name="Test event",
        short_description="A short description",
        description="A longer description",
        venue_name="The Place",
        owner_user=single_user,
        published=False,
        origin_sphere=default_sphere,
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

    event.created = timezone.now() - timedelta(minutes=61)
    event.save()
    call_command("reminder_publish")

    first_message = mail.outbox[0]
    assert first_message.subject == "Tollereds kalender: Kom ihåg att publicera"

    mail.outbox = []

    # Assert it's not sent twice
    call_command("reminder_publish")
    assert len(mail.outbox) == 0

    # Check that a notification to the sphere admin is sent
    event.published = True
    event.save()

    call_command("notifymail", "--cron", "--no-sys-exit")

    first_message = mail.outbox[0]
    assert first_message.subject == "Tollereds kalender: Event published: Test event"

    mail.outbox = []
    call_command("reminder_publish")
    assert len(mail.outbox) == 0
    mail.outbox = []
    call_command("notifymail", "--cron", "--no-sys-exit")
    assert len(mail.outbox) == 0


@pytest.mark.django_db()
def test_unlisted(default_sphere, single_user, default_sphere_notifications):  # noqa
    start = utils.get_now() + timedelta(days=14)
    end = start + timedelta(hours=2)
    event = models.Event.objects.create(
        name="Test event",
        short_description="A short description",
        description="A longer description",
        venue_name="The Place",
        owner_user=single_user,
        published=False,
        origin_sphere=default_sphere,
    )
    default_sphere.moderation = models.Sphere.MODERATION_SILENT
    default_sphere.save()
    event.spheres.add(default_sphere)
    models.EventTime.objects.create(
        event=event,
        start=start,
        end=end,
    )

    # Assert that we get notifications
    event.reset_moderation()
    event.refresh_from_db()

    assert event.unlisted

    call_command("notifymail", "--cron", "--no-sys-exit")
    first_message = mail.outbox[0]
    assert first_message.subject == "Tollereds kalender: Event unlisted: Test event"

    assert (
        reverse("calendar:event_detail", kwargs={"pk": event.id}) in first_message.body
    )

    expected_email = f"""Hej,

En ny händelse har publicerats.

Visa:
https://example.com/event/{event.id}/

Rubrik: {event.name}
Upplagd: (.+)

Tider:
\\* (.+)


Hälsningar,
Tollereds kalender

https://example.com
"""

    # print(expected_email)
    # print(first_message.body)

    expected_re = re.compile(expected_email)

    assert expected_re.match(first_message.body)

    # Check there are no double-sends
    mail.outbox = []
    call_command("notifymail", "--cron", "--no-sys-exit")
    assert len(mail.outbox) == 0

    # Assert that we also don't get notifications if open moderation
    default_sphere.moderation = models.Sphere.MODERATION_OPEN
    default_sphere.save()
    event.unlisted = False
    event.save()
    assert len(mail.outbox) == 0

    # Assert that we also don't get notifications if saved again but no
    # moderation reset
    default_sphere.moderation = models.Sphere.MODERATION_SILENT
    default_sphere.save()
    event.save()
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
        origin_sphere=default_sphere,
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
