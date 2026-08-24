"""
The template tags that drive the front page.

These carry most of the fork's own logic, so they are specified in detail.

Spec:
  week_days
    - covers today through Sunday; days with no events are dropped
    - groups on the *local* date, not the stored UTC date
    - shows one row per event per day, even if an event recurs that day
    - honours a category filter
    - excludes unpublished events
  later_this_month
    - starts the day after the week view ends, never overlapping it
    - falls forward a month when the current one is nearly over
  month_grid
    - Monday-first, always whole weeks, marks today and out-of-month days
    - marks the days already behind us, so the template can mute them
    - caps events per cell and reports the overflow
  event_category / category_list / recurrence_label / event_blurb
  add_to_calendar_links
    - UTC timestamps, a two-hour default when no end time, .ics for Apple
"""

from datetime import timedelta

import pytest
from django.test import RequestFactory
from tollered.apps.calendar import utils
from tollered.apps.calendar.models import Event
from tollered.apps.calendar.models import EventTime
from tollered.apps.calendar.templatetags import tollered_tags as tags


def ctx(user=None, request=None):
    return {"user": user, "request": request}


# --- week_days --------------------------------------------------------------


@pytest.mark.django_db
def test_week_days_groups_events_by_day(default_sphere, event_factory, categories):
    today = utils.get_now()
    days_to_sunday = 6 - today.weekday()
    if days_to_sunday < 1:
        pytest.skip("run on a Sunday; the remaining-week window is a single day")

    event_factory(name="Idag", days=0, hour=23)
    event_factory(name="Imorgon", days=1, hour=10)

    week = tags.week_days(ctx(), sphere=default_sphere)

    assert week["count"] == 2
    assert [d["day_number"] for d in week["days"]] == [
        today.day,
        (today + timedelta(days=1)).day,
    ]
    assert week["days"][0]["events"][0].event.name == "Idag"


@pytest.mark.django_db
def test_week_days_drops_empty_days(default_sphere, event_factory, categories):
    today = utils.get_now()
    if 6 - today.weekday() < 3:
        pytest.skip("not enough room left in the week for this case")

    event_factory(name="Om tre dagar", days=3, hour=12)

    week = tags.week_days(ctx(), sphere=default_sphere)

    assert len(week["days"]) == 1, "days without events must not be rendered"


@pytest.mark.django_db
def test_week_days_excludes_unpublished(default_sphere, event_factory, categories):
    if 6 - utils.get_now().weekday() < 1:
        pytest.skip("run on a Sunday")
    event_factory(name="Utkast", days=1, published=False)

    week = tags.week_days(ctx(), sphere=default_sphere)

    assert week["count"] == 0


@pytest.mark.django_db
def test_week_days_filters_by_category(default_sphere, event_factory, categories):
    if 6 - utils.get_now().weekday() < 1:
        pytest.skip("run on a Sunday")
    event_factory(name="Loppisen", days=1, category="loppis")
    event_factory(name="Mötet", days=1, category="moten")

    week = tags.week_days(ctx(), sphere=default_sphere, tag="loppis")

    assert week["count"] == 1
    assert week["days"][0]["events"][0].event.name == "Loppisen"


@pytest.mark.django_db
def test_week_days_ignores_the_past(default_sphere, event_factory, categories):
    event_factory(name="Igår", days=-1)

    week = tags.week_days(ctx(), sphere=default_sphere)

    assert week["count"] == 0


@pytest.mark.django_db
def test_week_days_shows_one_row_per_event_per_day(
    default_sphere, event_factory, categories
):
    """An event with two times on one day must not dominate the day's list."""
    if 6 - utils.get_now().weekday() < 1:
        pytest.skip("run on a Sunday")
    event = event_factory(name="Öppet hus", days=1, hour=10)
    start = (utils.get_now() + timedelta(days=1)).replace(hour=15, minute=0)
    EventTime.objects.create(event=event, start=start, end=start + timedelta(hours=1))

    week = tags.week_days(ctx(), sphere=default_sphere)

    assert week["count"] == 1


# --- later_this_month -------------------------------------------------------


@pytest.mark.django_db
def test_later_this_month_starts_after_the_week(
    default_sphere, event_factory, categories
):
    week = tags.week_days(ctx(), sphere=default_sphere)
    later = tags.later_this_month(ctx(), week, sphere=default_sphere)

    assert later["start"] == week["last"] + timedelta(days=1)


@pytest.mark.django_db
def test_later_this_month_does_not_repeat_the_week(
    default_sphere, event_factory, categories
):
    if 6 - utils.get_now().weekday() < 1:
        pytest.skip("run on a Sunday")
    event_factory(name="Den här veckan", days=1)

    week = tags.week_days(ctx(), sphere=default_sphere)
    later = tags.later_this_month(ctx(), week, sphere=default_sphere)

    names = [et.event.name for et in later["events"]]
    assert "Den här veckan" not in names


@pytest.mark.django_db
def test_later_this_month_respects_max_count(default_sphere, event_factory, categories):
    week = tags.week_days(ctx(), sphere=default_sphere)
    for i in range(8):
        event_factory(
            name="Senare {}".format(i),
            days=(week["last"] - utils.get_now().date()).days + 2 + i,
        )

    later = tags.later_this_month(ctx(), week, sphere=default_sphere, max_count=3)

    assert len(later["events"]) <= 3


# --- month_grid -------------------------------------------------------------


@pytest.mark.django_db
def test_month_grid_is_monday_first_and_whole_weeks(default_sphere, categories):
    month = tags.month_grid(ctx(), sphere=default_sphere)

    assert month["weekday_names"][0].upper().startswith("MÅN")
    assert all(len(week) == 7 for week in month["weeks"])
    assert month["weeks"][0][0]["date"].weekday() == 0


@pytest.mark.django_db
def test_month_grid_marks_today_and_neighbouring_months(default_sphere, categories):
    today = utils.get_now().date()
    month = tags.month_grid(ctx(), sphere=default_sphere)

    cells = [c for week in month["weeks"] for c in week]
    todays = [c for c in cells if c["today"]]
    assert len(todays) == 1
    assert todays[0]["date"] == today

    assert any(c["outside"] for c in cells), "leading/trailing days must be marked"
    assert all(not c["outside"] for c in cells if c["date"].month == today.month)


@pytest.mark.django_db
def test_month_grid_marks_the_days_already_behind_us(default_sphere, categories):
    today = utils.get_now().date()
    month = tags.month_grid(ctx(), sphere=default_sphere)

    cells = [c for week in month["weeks"] for c in week]
    assert all(c["past"] == (c["date"] < today) for c in cells)

    todays_cell = next(c for c in cells if c["today"])
    assert not todays_cell["past"], "today has not been and gone yet"


@pytest.mark.django_db
@pytest.mark.parametrize("offset,expected", [(2, False), (-2, True)])
def test_month_grid_past_follows_the_offset(
    default_sphere, categories, offset, expected
):
    """A month ahead holds nothing past; a month behind holds nothing else."""
    month = tags.month_grid(ctx(), sphere=default_sphere, month_offset=offset)
    cells = [c for week in month["weeks"] for c in week]
    assert all(c["past"] is expected for c in cells)


@pytest.mark.django_db
def test_month_grid_caps_events_per_day_and_reports_the_rest(
    default_sphere, event_factory, categories
):
    for i in range(5):
        event_factory(name="Nr {}".format(i), days=1, hour=9 + i)

    month = tags.month_grid(ctx(), sphere=default_sphere, max_per_day=3)

    target = (utils.get_now() + timedelta(days=1)).date()
    cell = next(c for week in month["weeks"] for c in week if c["date"] == target)
    assert len(cell["events"]) == 3
    assert cell["more"] == 2


@pytest.mark.django_db
def test_month_grid_offset_moves_whole_months(default_sphere, categories):
    """Offsetting must not overflow a day-of-month (e.g. 31 January + 1)."""
    this_month = tags.month_grid(ctx(), sphere=default_sphere)
    next_month = tags.month_grid(ctx(), sphere=default_sphere, month_offset=1)

    a, b = this_month["anchor"], next_month["anchor"]
    assert (b.year - a.year) * 12 + (b.month - a.month) == 1
    assert b.day == 1


@pytest.mark.django_db
def test_month_grid_offset_crosses_the_year(default_sphere, categories):
    far = tags.month_grid(ctx(), sphere=default_sphere, month_offset=13)
    now = tags.month_grid(ctx(), sphere=default_sphere)
    months = (far["anchor"].year - now["anchor"].year) * 12 + (
        far["anchor"].month - now["anchor"].month
    )
    assert months == 13


# --- categories -------------------------------------------------------------


@pytest.mark.django_db
def test_event_category_prefers_a_configured_category(
    default_sphere, event_factory, categories
):
    event = event_factory(category="loppis")
    cat = tags.event_category(event)
    assert cat["slug"] == "loppis"
    assert cat["css"] == "loppis"
    assert cat["name"] == "Loppis"


@pytest.mark.django_db
def test_event_category_falls_back_for_an_unknown_tag(
    default_sphere, event_factory, categories
):
    event = event_factory()
    event.tags.add("something-else")
    cat = tags.event_category(event)
    assert cat["css"] == "default", "an unmapped tag must still render a badge"


@pytest.mark.django_db
def test_event_category_is_none_without_tags(default_sphere, event_factory):
    assert tags.event_category(event_factory()) is None


@pytest.mark.django_db
def test_category_list_marks_the_active_one(categories):
    listed = tags.category_list(active="loppis")
    assert [c["slug"] for c in listed] == [
        "moten",
        "musik-kultur",
        "idrott-friluft",
        "barn-familj",
        "arbetsdag",
        "loppis",
    ]
    assert [c["slug"] for c in listed if c["active"]] == ["loppis"]


# --- blurb ------------------------------------------------------------------


@pytest.mark.django_db
def test_event_blurb_strips_markdown_and_truncates(default_sphere, event_factory):
    event = event_factory()
    event.description = "**Fet** text med [länk](https://example.org) och mer."
    event.save()

    blurb = tags.event_blurb(event, 200)

    assert "**" not in blurb and "](" not in blurb
    assert "Fet text" in blurb


@pytest.mark.django_db
def test_event_blurb_is_empty_without_a_description(default_sphere, event_factory):
    event = event_factory()
    event.description = ""
    event.short_description = ""
    event.save()
    assert tags.event_blurb(event) == ""


# --- add to calendar --------------------------------------------------------


@pytest.mark.django_db
def test_add_to_calendar_links_cover_the_services(
    default_sphere, event_factory, categories
):
    event = event_factory(name="Bymarknad")
    request = RequestFactory().get("/")
    links = tags.add_to_calendar_links(ctx(request=request), event)

    names = [link["name"] for link in links]
    assert "Google" in names and "Apple" in names and "Outlook" in names
    google = next(link for link in links if link["name"] == "Google")
    assert google["url"].startswith("https://calendar.google.com/")
    assert (
        "Bymarknad" in google["url"] or "Bymarknad".replace(" ", "+") in google["url"]
    )

    apple = next(link for link in links if link["name"] == "Apple")
    assert apple["download"] is True
    assert apple["url"].startswith("/feed/event/")


@pytest.mark.django_db
def test_add_to_calendar_uses_utc_timestamps(default_sphere, event_factory, categories):
    event = event_factory(name="Tidtest", days=1, hour=18)
    request = RequestFactory().get("/")
    links = tags.add_to_calendar_links(ctx(request=request), event)

    google = next(link for link in links if link["name"] == "Google")
    assert "Z%2F" in google["url"] or "Z/" in google["url"], "must be UTC basic format"


@pytest.mark.django_db
def test_add_to_calendar_defaults_a_two_hour_duration(default_sphere):
    """A zero-length entry is dropped by some clients, so give it a duration."""
    from tollered.apps.calendar.models import Sphere

    event = Event.objects.create(
        name="Utan sluttid", origin_sphere=Sphere.get_default()
    )
    start = utils.get_now() + timedelta(days=2)
    EventTime.objects.create(event=event, start=start, end=None)

    request = RequestFactory().get("/")
    links = tags.add_to_calendar_links(ctx(request=request), event)
    google = next(link for link in links if link["name"] == "Google")

    stamps = google["url"].split("dates=")[1].split("&")[0]
    first, second = stamps.replace("%2F", "/").split("/")
    assert first != second, "start and end must differ"


@pytest.mark.django_db
def test_add_to_calendar_is_empty_without_a_time(default_sphere):
    from tollered.apps.calendar.models import Sphere

    event = Event.objects.create(name="Utan tid", origin_sphere=Sphere.get_default())
    request = RequestFactory().get("/")
    assert tags.add_to_calendar_links(ctx(request=request), event) == []
