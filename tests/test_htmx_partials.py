"""
Boosted navigation must return a partial, not a whole page.

Spec:
  - Every page reachable from an hx-boost link renders base_partial.html when
    the request carries HX-Request, so htmx swaps exactly one #main into the
    document it already has.
  - A template that hardcodes {% extends "base.html" %} looks fine on a full
    load and breaks only under htmx: the swap drops a complete page — topbar,
    masthead, hero and all — inside #main, so every click stacks another
    header. That is what the month buttons on the front page did.
  - The same URL without HX-Request must still be a whole document.
"""

import re

import pytest
from django.urls import reverse

# Markers that only ever appear in the full chrome of base.html.
CHROME = ('class="topbar"', 'class="masthead"', "<footer")


def boosted_urls():
    return [
        "/",
        "/?v=month",
        "/?v=month&m=1",
        "/?v=week&tag=loppis",
        reverse("calendar:group_list"),
        reverse("calendar:location_list"),
        reverse("calendar:feeds"),
        reverse("news:about"),
        reverse("news:about_guidelines"),
        reverse("news:about_tips"),
        reverse("news:about_details"),
        reverse("news:about_cookies"),
    ]


@pytest.mark.django_db
@pytest.mark.parametrize("url", boosted_urls())
def test_boosted_request_returns_a_partial(client, default_sphere, categories, url):
    response = client.get(url, HTTP_HX_REQUEST="true")
    body = response.content.decode()

    assert response.status_code == 200
    assert "<!DOCTYPE" not in body.upper()
    assert body.count('id="main"') == 1, "the swap must produce exactly one #main"
    for marker in CHROME:
        assert marker not in body, "{} is chrome, it must not be swapped in".format(
            marker
        )


@pytest.mark.django_db
@pytest.mark.parametrize("url", boosted_urls())
def test_plain_request_still_returns_a_whole_page(
    client, default_sphere, categories, url
):
    response = client.get(url)
    body = response.content.decode()

    assert response.status_code == 200
    assert "<!DOCTYPE" in body.upper()
    assert 'class="masthead"' in body


@pytest.mark.django_db
def test_the_front_page_does_not_boost_its_way_into_the_create_form(
    client, default_sphere, categories
):
    """
    calendar/event/create.html adds its own {% addtoblock "js" %}, and
    base_partial.html has no render_block to receive it — swapped into #main
    the form would arrive without its script. The links to it therefore opt
    out of boosting, the same call event_owner_buttons.html already makes.

    Only the links inside .calendar-columns are checked; the masthead CTA sits
    outside every boosted region and needs no opt-out.
    """
    body = client.get("/").content.decode()
    columns = body.split('class="calendar-columns"', 1)[1]

    anchors = re.findall(
        r"<a [^>]*{}[^>]*>".format(re.escape(reverse("calendar:event_create"))), columns
    )
    assert anchors, "the sidebar promo and the empty state both link to the form"
    for anchor in anchors:
        assert 'hx-boost="false"' in anchor, anchor


@pytest.mark.django_db
def test_the_welcome_page_is_boostable(client, default_sphere, single_user):
    """It is linked from the profile page, which sits inside the boosted shell."""
    client.force_login(single_user)
    response = client.get(reverse("users:welcome"), HTTP_HX_REQUEST="true")

    body = response.content.decode()
    assert response.status_code == 200
    assert "<!DOCTYPE" not in body.upper()
    assert body.count('id="main"') == 1
