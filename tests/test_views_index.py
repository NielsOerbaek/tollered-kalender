"""
The front page.

Spec:
  - Defaults to the week view; ?v=month switches, and the choice survives a
    category filter (and vice versa).
  - An unknown ?tag= is ignored rather than 500ing or filtering to nothing.
  - Week and month offsets are clamped, so a crafted URL cannot walk the
    calendar — and the query planner — into the far future.
  - Reading the calendar sets no cookies at all.
  - Unpublished events never appear.
"""

import pytest
from django.urls import reverse


@pytest.mark.django_db
def test_index_defaults_to_the_week_view(client, default_sphere, categories):
    response = client.get("/")
    assert response.status_code == 200
    assert response.context["view_mode"] == "week"


@pytest.mark.django_db
def test_month_view(client, default_sphere, categories):
    response = client.get("/?v=month")
    assert response.status_code == 200
    assert response.context["view_mode"] == "month"


@pytest.mark.django_db
def test_category_filter_is_applied(client, default_sphere, categories):
    response = client.get("/?tag=loppis")
    assert response.context["active_tag"] == "loppis"


@pytest.mark.django_db
def test_unknown_category_is_ignored(client, default_sphere, categories):
    """A stale or hand-typed tag must not filter everything away."""
    response = client.get("/?tag=not-a-category")
    assert response.status_code == 200
    assert response.context["active_tag"] is None


@pytest.mark.django_db
def test_filter_survives_a_view_switch(client, default_sphere, categories):
    response = client.get("/?v=month&tag=loppis")
    assert response.context["view_mode"] == "month"
    assert response.context["active_tag"] == "loppis"
    assert response.context["tag_qs"] == "&tag=loppis"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "param,value,expected",
    [
        ("w", "999", 52),
        ("w", "-999", -52),
        ("m", "999", 24),
        ("m", "-999", -24),
    ],
)
def test_offsets_are_clamped(
    client, default_sphere, categories, param, value, expected
):
    response = client.get("/?{}={}".format(param, value))
    key = "week_offset" if param == "w" else "month_offset"
    assert response.context[key] == expected


@pytest.mark.django_db
@pytest.mark.parametrize("value", ["abc", "", "1.5", "1e3", "--1", "0x10"])
def test_junk_offsets_fall_back_to_zero(client, default_sphere, categories, value):
    response = client.get("/?w={}".format(value))
    assert response.status_code == 200
    assert response.context["week_offset"] == 0


@pytest.mark.django_db
def test_unicode_digits_are_accepted_and_clamped(client, default_sphere, categories):
    """
    Python's int() accepts any Unicode decimal digit, so "٣" parses as 3
    rather than raising. That is harmless — the value still goes through the
    same clamp — but worth pinning so nobody "fixes" it into a 500.
    """
    assert client.get("/?w=٣").context["week_offset"] == 3
    assert client.get("/?w=٩٩٩").context["week_offset"] == 52


@pytest.mark.django_db
def test_reading_the_calendar_sets_no_cookies(client, default_sphere, categories):
    """
    The footer promises no tracking and /news/about/kakor/ says a reader is
    given nothing. Upstream's analytics middleware forced a session cookie on
    every visitor; this is the regression guard for that.
    """
    response = client.get("/")
    assert response.status_code == 200
    assert not response.cookies, "a reader must not be given a cookie"


@pytest.mark.django_db
def test_other_reading_pages_set_no_cookies(client, default_sphere, categories):
    for url in ["/groups/", "/locations/", "/news/about/kakor/"]:
        response = client.get(url)
        assert response.status_code == 200
        assert not response.cookies, "{} set a cookie".format(url)


@pytest.mark.django_db
def test_unpublished_events_are_not_listed(
    client, default_sphere, event_factory, categories
):
    event_factory(name="Hemligt utkast", days=1, published=False)
    response = client.get("/")
    assert "Hemligt utkast" not in response.content.decode()


@pytest.mark.django_db
def test_published_event_is_listed(client, default_sphere, event_factory, categories):
    event_factory(name="Bymarknaden", days=1)
    response = client.get("/")
    assert "Bymarknaden" in response.content.decode()


@pytest.mark.django_db
def test_month_view_renders_with_events(
    client, default_sphere, event_factory, categories
):
    event_factory(name="I månadsvyn", days=1, category="loppis")
    response = client.get("/?v=month")
    assert response.status_code == 200
    assert "I månadsvyn" in response.content.decode()


@pytest.mark.django_db
def test_month_view_mutes_days_that_have_passed(client, default_sphere, categories):
    """
    Asserted a whole month either side of today, because the current month has
    no past cells at all when the 1st happens to fall on a Monday.
    """
    behind = client.get("/?v=month&m=-1").content.decode()
    ahead = client.get("/?v=month&m=1").content.decode()

    assert "monthgrid__cell--past" in behind
    assert "monthgrid__cell--past" not in ahead


@pytest.mark.django_db
def test_groups_and_locations_pages_render(client, default_sphere, categories):
    assert client.get(reverse("calendar:group_list")).status_code == 200
    assert client.get(reverse("calendar:location_list")).status_code == 200
