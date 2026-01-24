import pytest

from dukop.apps.calendar.models import Event


@pytest.mark.django_db()
def test_create_weekly_recurrence(single_event):  # noqa
    """
    Duplicate a single event.
    """

    single_event.tags = ["test"]
    single_event.save()

    new_event = single_event.duplicate()

    for field_name in Event._duplicate_fields:
        assert getattr(new_event, field_name) == getattr(single_event, field_name)

    # assert tags
    assert new_event.tags == ["test"]
    # assert spheres
    new_event_sphere_ids = new_event.spheres.all().values_list("id", flat=True)
    for sphere in single_event.spheres.all():
        assert sphere.id in new_event_sphere_ids
