import pytest
from django.core.files.base import ContentFile
from django.utils import timezone

from tollered.apps.calendar import models


@pytest.mark.django_db()
def test_duplicate_event(single_event):  # noqa
    """
    Duplicate a single event.
    """

    single_event.tags = ["test"]
    single_event.save()

    original_link = single_event.links.create(
        link="https://example.com",
    )
    original_image = single_event.images.create(
        image=ContentFile(content="data", name="test.invalid.jpeg")
    )

    new_event = single_event.duplicate()

    assert new_event.published is False

    # Assert no times are in the past
    assert not new_event.times.filter(end__lt=timezone.now()).exists()

    # Assert times exist in the future
    assert new_event.times.filter(end__gte=timezone.now()).exists()

    # Assert everything was copied
    for field_name in models.Event._duplicate_fields:
        assert getattr(new_event, field_name) == getattr(single_event, field_name)

    # assert tags
    assert new_event.tags == ["test"]
    # assert spheres
    new_event_sphere_ids = new_event.spheres.all().values_list("id", flat=True)
    for sphere in single_event.spheres.all():
        assert sphere.id in new_event_sphere_ids

    # assert links
    assert new_event.links.count() == 1
    assert new_event.links.first().link == original_link.link

    # assert images
    assert new_event.images.count() == 1
    assert new_event.images.first().image.read() == original_image.image.read()


@pytest.mark.django_db()
def test_duplicate_event_3_weeks_in_past(single_event_3_weeks_past):  # noqa
    """
    Duplicate a past event
    """
    new_event = single_event_3_weeks_past.duplicate()

    assert new_event.published is False

    # Assert no times are in the past
    assert not new_event.times.filter(end__lt=timezone.now()).exists()

    # Assert times exist in the future
    assert new_event.times.filter(end__gte=timezone.now()).exists()


@pytest.mark.django_db()
def test_duplicate_event_with_recurrence(single_event):  # noqa
    """
    Duplicate an event with recurrence
    """

    single_event.tags = ["test"]
    single_event.save()
    recurrence = models.EventRecurrence.objects.create(
        event=single_event,
        event_time_anchor=single_event.times.first(),
        every_week=True,
    )
    recurrence.sync()

    new_event = single_event.duplicate()

    assert new_event.recurrences.count() == 1

    # Nothing is in the past
    assert not new_event.times.filter(end__lt=timezone.now()).exists()

    # But something is in the future!
    assert new_event.times.filter(end__gte=timezone.now()).count() > 180 // 7

    # It would be interesting if we could ensure to duplicate events on the same
    # weekday... but it's a bit tricky with the many different recurrence rules
    # so we're not doing that for now.
    # original_weekday = localtime(single_event.times.first().start).weekday()
