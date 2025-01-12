from datetime import timedelta

from dukop.apps.calendar import models
from dukop.apps.calendar.utils import get_now
from dukop.apps.calendar.utils import timedelta_fixed_time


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
        base_cnt = default_length_days // 30
        # The amount of months that fit in 180 days depends
        expected_counts = [base_cnt - 1, base_cnt]
    else:
        expected_counts = []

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

    for i, event_time in enumerate(recurrence.times.future()):
        # Ensure that the weekday is correct
        print(f"comparing {i} {event_time.start} - weekday should be {new_weekday}")
        assert event_time.start.weekday() == new_weekday
        # Ensure that the duration is correct
        assert int((event_time.end - event_time.start).total_seconds()) == 60 * 60 * 24
