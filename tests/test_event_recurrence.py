import calendar
from datetime import timedelta

import pytest
from django.utils.timezone import localtime
from freezegun import freeze_time

from tollered.apps.calendar import models
from tollered.apps.calendar.utils import get_now
from tollered.apps.calendar.utils import timedelta_fixed_time


# Number of days that an event recurs when no end date is given
default_length_days = 180


def do_recurrence_edit_in_past(
    single_event, weekly=False, biweekly_odd=False, first_week_of_month=False
):
    """
    Create and test weekly recurrence.
    The start time is created in the past.
    The event is populated and then the anchor (start time) is edited.
    """
    anchor_time = single_event.times.first()
    anchor_time.start = timedelta_fixed_time(get_now(), days=-14)
    anchor_time.end = anchor_time.start + timedelta(hours=2)

    old_weekday = anchor_time.start.weekday()

    assert anchor_time.start.weekday() == old_weekday

    recurrence = models.EventRecurrence.objects.create(
        event=single_event,
        event_time_anchor=anchor_time,
        every_week=weekly,
        biweekly_odd=biweekly_odd,
        first_week_of_month=first_week_of_month,
    )
    recurrence.sync()

    weeks_in_interval = default_length_days // 7
    if weekly:
        expected_counts = [weeks_in_interval, weeks_in_interval + 1]
    elif biweekly_odd:
        expected_counts = [weeks_in_interval // 2, weeks_in_interval // 2 + 1]
    elif first_week_of_month:
        # If first occurrence is 7th of February:
        # 7th of February + 180 days = August 6th, that will fit 7 occurrences!
        # 1st of Jan + 180 days = June 30 = 6 occurrences
        # 4th of June + 180 days = Dec 1st = 5 occurrences
        expected_counts = [5, 6, 7]

    assert recurrence.times.all().count() in expected_counts
    # The anchor time is 2 weeks in the past on the same weekday as "now", but we do NOT expect
    # the today's date to be part of the generated set since it's already in the past.
    assert recurrence.times.all().first().start.date() != get_now().date()

    # Now move the anchor by 1 day
    new_anchor_start_time = timedelta_fixed_time(
        recurrence.event_time_anchor.start, days=1
    )

    new_weekday = new_anchor_start_time.weekday()

    # Make sure the weekday shifted by 1 day.
    assert new_weekday - 1 == old_weekday or new_weekday == 0

    # Push the anchor event 1 day and save
    recurrence.event_time_anchor.start = new_anchor_start_time
    recurrence.event_time_anchor.end = timedelta_fixed_time(
        recurrence.event_time_anchor.start, days=1
    )
    recurrence.event_time_anchor.save()
    recurrence.sync()
    # assert that the end time and start time are still 24 hours from one another
    assert (
        int(
            (
                recurrence.event_time_anchor.end - recurrence.event_time_anchor.start
            ).total_seconds()
        )
        == 60 * 60 * 24
    )

    if weekly:
        # Since this is a weekly occurrence, we expect the first one to happen within the
        # next 7 days
        assert (recurrence.times.all().first().start - get_now()).days <= 7
    elif biweekly_odd:
        # Since this is a biweekly occurrence, we expect the first one to happen within the
        # next 14 days
        assert (recurrence.times.all().first().start - get_now()).days <= 14
    elif first_week_of_month:
        # Since this is a biweekly occurrence, we expect the first one to happen within the
        # next 31 days + 7
        assert (recurrence.times.all().first().start - get_now()).days <= 38
        assert recurrence.times.all().first().start.day <= 7

    # Assert that for all recurrences, the start and end time are 24 hours from one another
    for i, event_time in enumerate(recurrence.times.future()):
        # Ensure that the weekday is correct
        assert event_time.start.weekday() == new_weekday


@pytest.mark.django_db()
def test_weekdays():
    assert models.Weekday.objects.all().count() > 0


@pytest.mark.django_db()
def test_create_weekly_recurrence(single_event):  # noqa
    """
    Create and test weekly recurrence
    """
    original_weekday = localtime(single_event.times.first().start).weekday()
    recurrence = models.EventRecurrence.objects.create(
        event=single_event,
        event_time_anchor=single_event.times.first(),
        every_week=True,
    )
    recurrence.sync()
    # Because the first event is now(), we will always fit 53 events in default_length_days days
    expected_count = default_length_days // 7 + 1
    assert recurrence.times.all().count() == expected_count

    for event_time in recurrence.times.all():
        assert localtime(event_time.start).weekday() == original_weekday

    recurrence.sync()
    assert recurrence.times.all().count() == expected_count


@pytest.mark.django_db()
def test_create_biweekly_odd_recurrence(single_event):  # noqa
    """
    Create and test weekly recurrence
    """
    recurrence = models.EventRecurrence.objects.create(
        event=single_event,
        event_time_anchor=single_event.times.first(),
        biweekly_odd=True,
    )
    recurrence.sync()
    assert recurrence.times.first() == single_event.times.first()

    expected_counts = [default_length_days // 14 + 1, default_length_days // 14 + 2]

    assert recurrence.times.all().count() in expected_counts
    recurrence.sync()
    assert recurrence.times.all().count() in expected_counts


@pytest.mark.django_db()
def test_create_biweekly_even_recurrence(single_event):  # noqa
    """
    Create and test weekly recurrence
    """
    recurrence = models.EventRecurrence.objects.create(
        event=single_event,
        event_time_anchor=single_event.times.first(),
        biweekly_even=True,
    )
    recurrence.sync()
    assert recurrence.times.first() == single_event.times.first()

    expected_counts = (
        default_length_days // 14 + 1,
        default_length_days // 14 + 2,
    )

    assert recurrence.times.all().count() in expected_counts
    recurrence.sync()
    assert recurrence.times.all().count() in expected_counts


@pytest.mark.django_db()
def test_create_first_week_of_month_recurrence(single_event):  # noqa
    """
    Create and test weekly recurrence
    """
    original_weekday = single_event.times.first().start.weekday()
    anchor_event_time = single_event.times.first()
    recurrence = models.EventRecurrence.objects.create(
        event=single_event,
        event_time_anchor=anchor_event_time,
        first_week_of_month=True,
    )
    recurrence.sync()

    assert recurrence.times.all().first() == anchor_event_time
    for event_time in recurrence.times.all():
        assert event_time.start.weekday() == original_weekday
        if event_time != anchor_event_time:
            assert event_time.start.day < 8

    expected_counts = [default_length_days // 30, default_length_days // 30 + 1]
    assert recurrence.times.all().count() in expected_counts
    recurrence.sync()
    assert recurrence.times.all().count() in expected_counts


@pytest.mark.django_db()
def test_create_second_week_of_month_recurrence(single_event):  # noqa
    """
    Create and test weekly recurrence
    """
    original_weekday = single_event.times.first().start.weekday()
    anchor_event_time = single_event.times.first()
    recurrence = models.EventRecurrence.objects.create(
        event=single_event,
        event_time_anchor=single_event.times.first(),
        second_week_of_month=True,
    )
    recurrence.sync()

    assert recurrence.times.all().first() == anchor_event_time
    for event_time in recurrence.times.all():
        assert event_time.start.weekday() == original_weekday
        if event_time != anchor_event_time:
            assert event_time.start.day >= 8 < 15

    expected_counts = [default_length_days // 30, default_length_days // 30 + 1]
    assert recurrence.times.all().count() in expected_counts
    recurrence.sync()
    assert recurrence.times.all().count() in expected_counts


@pytest.mark.django_db()
def test_create_third_week_of_month_recurrence(single_event):  # noqa
    """
    Create and test weekly recurrence
    """
    original_weekday = single_event.times.first().start.weekday()
    anchor_event_time = single_event.times.first()
    recurrence = models.EventRecurrence.objects.create(
        event=single_event,
        event_time_anchor=single_event.times.first(),
        third_week_of_month=True,
    )
    recurrence.sync()

    assert recurrence.times.all().first() == anchor_event_time
    for event_time in recurrence.times.all():
        assert event_time.start.weekday() == original_weekday
        if event_time != anchor_event_time:
            assert event_time.start.day >= 14 < 22

    expected_counts = [default_length_days // 30, default_length_days // 30 + 1]
    assert recurrence.times.all().count() in expected_counts
    recurrence.sync()
    assert recurrence.times.all().count() in expected_counts


@pytest.mark.django_db()
def test_last_day_of_month_recurrence(single_event):  # noqa
    """
    Create and test weekly recurrence
    """
    original_weekday = single_event.times.first().start.weekday()
    anchor_event_time = single_event.times.first()
    recurrence = models.EventRecurrence.objects.create(
        event=single_event,
        event_time_anchor=single_event.times.first(),
        last_week_of_month=True,
    )
    recurrence.sync()

    assert recurrence.times.all().first() == anchor_event_time
    for event_time in recurrence.times.all():
        print(f"{event_time} - {event_time.start.weekday()}")
        assert event_time.start.weekday() == original_weekday
        if event_time != anchor_event_time:
            __, last_day = calendar.monthrange(
                event_time.start.year, event_time.start.month
            )
            assert event_time.start.day > last_day - 7

    # There are 30 days average in a month.
    # But if we are already on the last day of the month, and the upcoming months (for instance 31/12+180 days)
    # then we can fit (last day of december) => 29/6 (where the last weekday can already have occurred)
    # = 7 occurrences. However, we might also have 5 occurrences.
    # This is not so sensitive: We just wanna guarantee really that this is fairly predictable and doesn't result
    # in some unexpectedly long or short series.
    months_in_default_days = default_length_days // 30
    expected_counts = [
        months_in_default_days - 1,
        months_in_default_days,
        months_in_default_days + 1,
    ]
    assert recurrence.times.all().count() in expected_counts
    recurrence.sync()
    assert recurrence.times.all().count() in expected_counts


@pytest.mark.django_db()
def test_edit_weekly_recurrence(single_event):  # noqa
    """
    Create and test weekly recurrence
    """
    recurrence = models.EventRecurrence.objects.create(
        event=single_event,
        event_time_anchor=single_event.times.first(),
        every_week=True,
    )
    recurrence.sync()
    # Because the first event is now(), we will always fit 53 events in default_length_days days
    expected_count = default_length_days // 7 + 1
    assert recurrence.times.all().count() == expected_count

    new_anchor_start_time = timedelta_fixed_time(
        recurrence.event_time_anchor.start, days=1
    )
    # Push the anchor event 1 day and save
    recurrence.event_time_anchor.start = new_anchor_start_time
    recurrence.event_time_anchor.end = timedelta_fixed_time(
        recurrence.event_time_anchor.end, days=1
    )
    recurrence.event_time_anchor.save()
    recurrence.sync()

    for i, event_time in enumerate(recurrence.times.all()):
        assert event_time.start == timedelta_fixed_time(
            new_anchor_start_time, days=7 * i
        )


@pytest.mark.django_db()
def test_edit_weekly_recurrence_past_start(single_event):  # noqa
    """
    Create and test weekly recurrence.
    The start time is created in the past.
    The event is populated and then the anchor (start time) is edited.
    """
    do_recurrence_edit_in_past(single_event, weekly=True)


# TODO: Fix this!!
@pytest.mark.django_db()
@pytest.mark.skip("This is currently broken")
@freeze_time("2024-12-02 00:01:00", tz_offset=1)
def test_edit_weekly_recurrence_past_start_sunday_after_midnight(single_event):  # noqa
    """
    Create and test weekly recurrence.
    The start time is created in the past.
    The event is populated and then the anchor (start time) is edited.
    """
    do_recurrence_edit_in_past(single_event, weekly=True)


@pytest.mark.django_db()
def test_edit_biweekly_recurrence_past_start(single_event):  # noqa
    """
    Create and test weekly recurrence.
    The start time is created in the past.
    The event is populated and then the anchor (start time) is edited.
    """
    do_recurrence_edit_in_past(single_event, biweekly_odd=True)


@pytest.mark.django_db()
def test_edit_first_week_of_month_recurrence_past_start(single_event):  # noqa
    """
    Create and test weekly recurrence.
    The start time is created in the past.
    The event is populated and then the anchor (start time) is edited.
    """
    do_recurrence_edit_in_past(single_event, first_week_of_month=True)


@pytest.mark.django_db()
def test_shorten_weekly_recurrence(single_event):  # noqa
    """
    Create and test weekly recurrence
    """
    recurrence = models.EventRecurrence.objects.create(
        event=single_event,
        event_time_anchor=single_event.times.first(),
        every_week=True,
    )
    recurrence.sync()
    # Because the first event is now(), we will always fit 53 events in default_length_days days
    expected_count = default_length_days // 7 + 1
    assert recurrence.times.all().count() == expected_count

    original_count = recurrence.times.all().count()
    recurrence.end = timedelta_fixed_time(
        recurrence.event_time_anchor.start, days=default_length_days - 7
    ).date()
    recurrence.sync()
    assert recurrence.times.filter(start__gte=recurrence.end).count() == 0
    assert recurrence.times.all().count() == original_count - 1


@pytest.mark.django_db()
def test_recurrence_dst_backwards(single_event):  # noqa
    now = get_now()
    if now.month > 10 or (now.month == 10 and now.day >= 10):
        year = now.year + 1
    else:
        year = now.year

    # Put the beginning of the event just before DST change backwards
    first_time = single_event.times.first()
    first_time.start = first_time.start.replace(day=10, month=10, year=year)
    first_time.end = first_time.end.replace(day=10, month=10, year=year)
    first_time.save()

    recurrence = models.EventRecurrence.objects.create(
        event=single_event,
        event_time_anchor=first_time,
        every_week=True,
    )

    recurrence.sync(create_old_times=True)

    for time in recurrence.times.all():
        assert localtime(time.end).hour == localtime(first_time.end).hour


@pytest.mark.django_db()
def test_create_weekly_recurrence_past(single_event_3_weeks_past):  # noqa
    """
    Create and test weekly recurrence
    """
    original_weekday = localtime(
        single_event_3_weeks_past.times.first().start
    ).weekday()
    original_hour = localtime(single_event_3_weeks_past.times.first().start).hour
    recurrence = models.EventRecurrence.objects.create(
        event=single_event_3_weeks_past,
        event_time_anchor=single_event_3_weeks_past.times.first(),
        every_week=True,
    )
    recurrence.sync(create_old_times=False)
    single_event_3_weeks_past.recurrence = recurrence
    single_event_3_weeks_past.save()

    # The -1 is because the anchor event in the past is allowed
    expected_counts = default_length_days // 7, default_length_days // 7 + 1
    assert recurrence.times.all().count() in expected_counts

    for event_time in recurrence.times.all():
        assert localtime(event_time.start).weekday() == original_weekday
        assert localtime(event_time.start).hour == original_hour

    recurrence.sync()
    assert recurrence.times.all().count() in expected_counts
