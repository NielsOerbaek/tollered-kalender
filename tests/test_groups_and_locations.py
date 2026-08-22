"""
A Location is a Group with a child row (multi-table inheritance), so the two
kinds share a table and a primary key. These tests pin down the two places
where that has bitten us.
"""

import pytest
from django.contrib.admin.sites import site
from django.test import RequestFactory
from django.urls import reverse

from tollered.apps.calendar.models import Event
from tollered.apps.users.models import Group, Location, User


@pytest.fixture
def superuser_client(db, client):
    user = User.objects.create(email="su@example.com", is_staff=True, is_superuser=True)
    client.force_login(user)
    return client


@pytest.fixture
def group_admin_queryset(db):
    admin = site._registry[Group]
    return admin, admin.get_queryset(RequestFactory().get("/"))


def test_changelist_shows_both_kinds_and_says_which(superuser_client):
    """The group changelist lists locations too -- so it must label them."""
    Group.objects.create(name="Kalendergruppen")
    Location.objects.create(name="Kalendergruppens bestyrelseslokale")

    response = superuser_client.get(reverse("admin:users_group_changelist"))

    assert response.status_code == 200
    body = response.content.decode()
    assert "Kalendergruppen" in body
    assert "Kalendergruppens bestyrelseslokale" in body
    assert "Grupp" in body
    assert "Plats" in body


def test_type_column_distinguishes_group_from_location(group_admin_queryset):
    admin, queryset = group_admin_queryset
    plain = Group.objects.create(name="En grupp")
    venue = Location.objects.create(name="En plats")

    rows = {row.pk: row for row in queryset}

    assert rows[plain.pk].is_location is False
    assert rows[venue.pk].is_location is True
    assert admin.group_type(rows[plain.pk]) == "Grupp"
    assert admin.group_type(rows[venue.pk]) == "Plats"


def test_locations_stay_selectable_as_hosts(group_admin_queryset):
    """
    EventAdmin autocompletes "host" and "owner_group" through GroupAdmin's
    queryset, and a location is allowed to host events -- so this queryset
    must not filter locations out.
    """
    _, queryset = group_admin_queryset
    venue = Location.objects.create(name="Bygdegården")

    assert queryset.filter(pk=venue.pk).exists()


def test_deleting_a_venue_keeps_its_events(default_sphere):
    """
    Deleting a Location deletes its parent Group row as well, so both `host`
    and `location` are cut at once. Neither may take the event with it; the
    denormalised venue details are what the page falls back to.
    """
    venue = Location.objects.create(name="Bygdegården")
    event = Event.objects.create(
        name="Loppis",
        host=venue,
        location=venue,
        venue_name="Bygdegården",
        origin_sphere=default_sphere,
    )

    venue.delete()
    event.refresh_from_db()

    assert not Group.objects.filter(pk=venue.pk).exists()
    assert event.location_id is None
    assert event.host_id is None
    assert event.venue_name == "Bygdegården"
