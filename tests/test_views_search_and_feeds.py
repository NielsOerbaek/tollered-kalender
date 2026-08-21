"""
Search, feeds and the pages that have no other home.

Spec:
  search
    - Free-text search matches name, description, venue and host. Upstream
      only supported tag filtering, so this whole feature is the fork's.
    - Searching shows upcoming events first, and never unpublished ones.
    - An empty or missing query renders rather than erroring.
  feeds
    - iCal and RSS respond, carry the event, and are branded for Tollered.
    - The .ics filename is not upstream's.
  static pages
    - Every about page, including the cookie page, renders.
"""
import pytest
from django.urls import reverse


# --- search -----------------------------------------------------------------


def search(client, q):
    return client.get(reverse("calendar:event_search_query") + "?q=" + q)


@pytest.mark.django_db
def test_search_matches_the_name(client, default_sphere, event_factory, categories):
    event_factory(name="Bymarknad vid bygdegården", days=2)
    response = search(client, "bymarknad")
    assert response.status_code == 200
    assert "Bymarknad" in response.content.decode()


@pytest.mark.django_db
def test_search_matches_the_description(
    client, default_sphere, event_factory, categories
):
    event = event_factory(name="Något", days=2)
    event.description = "Vi röjer stigen mot Nääs"
    event.save()

    assert "Något" in search(client, "Nääs").content.decode()


@pytest.mark.django_db
def test_search_matches_the_venue(client, default_sphere, event_factory, categories):
    event_factory(name="Mötet", days=2, venue_name="Hillefors grynkvarn")
    assert "Mötet" in search(client, "grynkvarn").content.decode()


@pytest.mark.django_db
def test_search_is_case_insensitive(
    client, default_sphere, event_factory, categories
):
    event_factory(name="Loppis i kvarnen", days=2)
    assert "Loppis" in search(client, "LOPPIS").content.decode()


@pytest.mark.django_db
def test_search_excludes_unpublished(
    client, default_sphere, event_factory, categories
):
    event_factory(name="Hemligt utkast", days=2, published=False)
    assert "Hemligt utkast" not in search(client, "hemligt").content.decode()


@pytest.mark.django_db
def test_search_with_no_match_still_renders(
    client, default_sphere, event_factory, categories
):
    event_factory(name="Något helt annat", days=2)
    response = search(client, "finnsinte")
    assert response.status_code == 200


@pytest.mark.django_db
def test_search_without_a_query_renders(client, default_sphere, categories):
    assert client.get(reverse("calendar:event_search_query")).status_code == 200


@pytest.mark.django_db
def test_search_does_not_break_on_odd_input(
    client, default_sphere, event_factory, categories
):
    for q in ["%", "_", "'", '"', "100%", "a" * 300, "<script>"]:
        assert search(client, q).status_code == 200, "failed on {!r}".format(q)


# --- feeds ------------------------------------------------------------------


@pytest.mark.django_db
def test_ical_feed_carries_the_event(
    client, default_sphere, event_factory, categories
):
    event_factory(name="Kalenderhändelse", days=3)
    response = client.get(reverse("calendar:feed_ical"))

    assert response.status_code == 200
    body = response.content.decode()
    assert "BEGIN:VCALENDAR" in body
    assert "Kalenderhändelse" in body


@pytest.mark.django_db
def test_ical_is_branded_for_tollered(client, default_sphere, categories):
    response = client.get(reverse("calendar:feed_ical"))
    body = response.content.decode()
    assert "dukop" not in body.lower(), "the product id was upstream's"


@pytest.mark.django_db
def test_rss_feed_renders(client, default_sphere, event_factory, categories):
    event_factory(name="RSS-händelse", days=3)
    response = client.get(reverse("calendar:feed_rss"))
    assert response.status_code == 200
    assert "RSS-händelse" in response.content.decode()


@pytest.mark.django_db
def test_single_event_ics_download(
    client, default_sphere, event_factory, categories
):
    event = event_factory(name="En enda", days=3)
    response = client.get(
        reverse("calendar:feed_event_ical", kwargs={"event_id": event.pk})
    )
    assert response.status_code == 200
    assert "BEGIN:VCALENDAR" in response.content.decode()


# --- static-ish pages -------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    "name",
    [
        "news:about",
        "news:about_guidelines",
        "news:about_tips",
        "news:about_details",
        "news:about_cookies",
        "calendar:feeds",
    ],
)
def test_informational_pages_render(client, default_sphere, categories, name):
    assert client.get(reverse(name)).status_code == 200


@pytest.mark.django_db
def test_cookie_page_lists_every_cookie_we_set(client, default_sphere, categories):
    """If a cookie is added, this page has to be updated with it."""
    body = client.get(reverse("news:about_cookies")).content.decode()
    for cookie in ["sessionid", "csrftoken", "tollered_konto"]:
        assert cookie in body, "{} is set but undocumented".format(cookie)
