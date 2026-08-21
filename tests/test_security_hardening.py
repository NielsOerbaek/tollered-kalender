"""
Security properties that were absent or broken upstream.

These are regression guards, not feature tests. Each one corresponds to
something that was actually wrong at some point in this fork's history.

Spec:
  - CsrfViewMiddleware is installed and enforcing. Upstream shipped without
    it, so no POST on the site was ever validated: every form was forgeable
    while a villager was logged in.
  - The analytics app is gone and no reading page issues a cookie.
  - Event editing is owner-scoped.
  - The event form's tag field offers the real categories, so saving cannot
    silently strip an event's category.
"""
import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse
from tollered.apps.calendar.models import Event


# --- CSRF -------------------------------------------------------------------


def test_csrf_middleware_is_installed():
    assert any(
        "CsrfViewMiddleware" in m for m in settings.MIDDLEWARE
    ), "upstream ships without it; every POST would be unvalidated"


@pytest.mark.django_db
def test_post_without_a_csrf_token_is_rejected(default_sphere):
    """The default test client disables CSRF checks, so ask for them."""
    client = Client(enforce_csrf_checks=True)
    response = client.post(
        reverse("users:login"), {"email": "someone@example.org"}
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_post_with_a_csrf_token_is_accepted(default_sphere):
    client = Client(enforce_csrf_checks=True)
    client.get(reverse("users:login") + "?steg=in")
    token = client.cookies["csrftoken"].value

    response = client.post(
        reverse("users:login"),
        {"email": "someone@example.org", "csrfmiddlewaretoken": token},
    )
    assert response.status_code == 302


# --- no tracking ------------------------------------------------------------


def test_the_analytics_app_is_gone():
    assert not any("analytics" in app for app in settings.INSTALLED_APPS)
    assert not any("analytics" in m for m in settings.MIDDLEWARE)


@pytest.mark.django_db
def test_a_reader_is_never_given_a_session(client, default_sphere, categories):
    """
    Upstream's analytics middleware called request.session.save() on every
    request, handing a 14-day cookie to anyone who so much as read the page.
    """
    from django.contrib.sessions.models import Session

    client.get("/")
    client.get("/groups/")
    client.get("/news/about/")

    assert Session.objects.count() == 0


# --- ownership --------------------------------------------------------------


@pytest.mark.django_db
def test_another_user_cannot_edit_your_event(
    client, default_sphere, single_event, other_user
):
    client.force_login(other_user)
    response = client.get(
        reverse("calendar:event_update", kwargs={"pk": single_event.pk})
    )
    assert response.status_code == 404


@pytest.mark.django_db
def test_owner_can_open_the_edit_form(
    client, default_sphere, single_event, single_user, categories
):
    client.force_login(single_user)
    response = client.get(
        reverse("calendar:event_update", kwargs={"pk": single_event.pk})
    )
    assert response.status_code == 200


# --- categories survive an edit ---------------------------------------------


@pytest.mark.django_db
def test_the_form_offers_the_real_categories(
    default_sphere, single_event, single_user, categories
):
    """
    The tags field used to be driven by TagProperty ("featured tags"), of
    which there are none — so it rendered empty, an event created through the
    UI could never be given a category, and saving one wiped any it had.
    """
    from tollered.apps.calendar.forms import EventForm

    form = EventForm(instance=single_event, user=single_user)
    offered = {label for _value, label in form.fields["tags"].choices}

    assert "Loppis" in offered
    assert "Möten" in offered


@pytest.mark.django_db
def test_an_existing_tag_is_preserved_as_a_choice(
    default_sphere, event_factory, single_user, categories
):
    """
    An event tagged with something no longer configured must still have that
    tag offered, or saving the form would quietly strip it.
    """
    from tollered.apps.calendar.forms import EventForm

    event = event_factory(name="Med gammal tagg")
    event.tags.add("nedlagd-kategori")

    form = EventForm(instance=event, user=single_user)
    offered = {label for _value, label in form.fields["tags"].choices}

    assert "nedlagd-kategori" in offered
    assert "nedlagd-kategori" in (form.fields["tags"].initial or [])


# --- error pages ------------------------------------------------------------


@pytest.mark.django_db
def test_a_missing_event_is_a_404_not_a_500(client, default_sphere):
    response = client.get(
        reverse("calendar:event_detail", kwargs={"pk": 999999})
    )
    assert response.status_code == 404


@pytest.mark.django_db
def test_unpublished_event_is_hidden_from_strangers(
    client, default_sphere, event_factory
):
    event = event_factory(name="Utkast", published=False)
    response = client.get(
        reverse("calendar:event_detail", kwargs={"pk": event.pk})
    )
    assert response.status_code == 404
    assert Event.objects.filter(pk=event.pk).exists(), "hidden, not deleted"
