from datetime import timedelta

import pytest
from django.test.client import MULTIPART_CONTENT
from django.utils import timezone
from dukop.apps.calendar.models import Event
from ninja import UploadedFile

from .fixtures_calendar import default_sphere  # noqa
from .fixtures_calendar import single_event  # noqa
from .fixtures_users import ninja_client  # noqa
from .fixtures_users import single_user  # noqa
from .fixtures_users import single_user_api_token  # noqa


@pytest.mark.django_db(transaction=True)
def test_invalid_token(
    single_user_api_token, default_sphere, single_event, client  # noqa
):
    r = client.get("/api/v1/event/1/")
    assert r.status_code == 401


@pytest.mark.django_db(transaction=True)
def test_get_event(
    single_user_api_token, default_sphere, single_event, ninja_client  # noqa
):
    assert single_event.owner_user == single_user_api_token.user
    r = ninja_client.get(
        f"/event/{single_event.id}/",
        content_type="application/json",
        headers={"AUTHORIZATION": f"Bearer {single_user_api_token.api_token}"},
    )
    assert r.status_code == 200


@pytest.mark.django_db(transaction=True)
def test_create_event(
    single_user_api_token, default_sphere, single_event, ninja_client  # noqa
):
    data = {
        "event": {
            "name": "test",
            "short_description": "",
            "description": "test",
            "origin_sphere_id": default_sphere.id,
            "host_id": single_user_api_token.user.dukop_groups.all()[0].id,
            "location_id": single_user_api_token.user.dukop_groups.all()
            .locations()[0]
            .id,
            "online": False,
            "location_tba": False,
            "is_cancelled": False,
            "venue_name": "test",
            "street": "",
            "city": "",
            "zip_code": "",
            "display_owner_user": False,
        },
        "times": [
            {
                "start": timezone.now() + timedelta(days=10),
                "end": timezone.now() + timedelta(days=10, hours=2),
                "is_cancelled": False,
                "description": "",
            }
        ],
    }
    r = ninja_client.post(
        "event/",
        json=data,
        content_type="application/json",
        headers={"AUTHORIZATION": f"Bearer {single_user_api_token.api_token}"},
    )

    assert r.status_code == 200

    event_created = r.json()

    assert event_created["id"] > 0
    assert event_created["name"] == "test"

    event = Event.objects.get(id=event_created["id"])

    assert event.name == "test"
    assert not event.published

    assert "http" in event_created["edit_link"]
    assert "://" in event_created["edit_link"]
    assert "/event/update" in event_created["edit_link"]


@pytest.mark.django_db(transaction=True)
def test_create_event_with_image(
    single_user_api_token, default_sphere, single_event, ninja_client  # noqa
):
    data = {
        "event": {
            "name": "test",
            "short_description": "",
            "description": "test",
            "origin_sphere_id": default_sphere.id,
            "host_id": single_user_api_token.user.dukop_groups.all()[0].id,
            "location_id": single_user_api_token.user.dukop_groups.all()
            .locations()[0]
            .id,
            "online": False,
            "location_tba": False,
            "is_cancelled": False,
            "venue_name": "test",
            "street": "",
            "city": "",
            "zip_code": "",
            "display_owner_user": False,
        },
        "times": [
            {
                "start": timezone.now() + timedelta(days=10),
                "end": timezone.now() + timedelta(days=10, hours=2),
                "is_cancelled": False,
                "description": "",
            }
        ],
    }
    r = ninja_client.post(
        "event/",
        json=data,
        content_type="application/json",
        headers={"AUTHORIZATION": f"Bearer {single_user_api_token.api_token}"},
    )

    assert r.status_code == 200

    event_created = r.json()

    event = Event.objects.get(id=event_created["id"])

    r = ninja_client.post(
        f"event_image/{event.id}/",
        FILES={
            "image": UploadedFile(open("tests/data/test.png", "rb"), "test.png"),
        },
        content_type=MULTIPART_CONTENT,
        headers={"AUTHORIZATION": f"Bearer {single_user_api_token.api_token}"},
    )

    assert r.status_code == 200


@pytest.mark.django_db(transaction=True)
def test_edit_event(
    single_user_api_token, default_sphere, single_event, ninja_client  # noqa
):
    data = {
        "event": {
            "name": "test",
            "short_description": "",
            "description": "test",
            "origin_sphere_id": default_sphere.id,
            "host_id": single_user_api_token.user.dukop_groups.all()[0].id,
            "location_id": single_user_api_token.user.dukop_groups.all()
            .locations()[0]
            .id,
            "online": False,
            "location_tba": False,
            "is_cancelled": False,
            "venue_name": "test",
            "street": "",
            "city": "",
            "zip_code": "",
            "display_owner_user": False,
        },
        "times": [
            {
                "start": timezone.now() + timedelta(days=10),
                "end": timezone.now() + timedelta(days=10, hours=2),
                "is_cancelled": False,
                "description": "",
            }
        ],
    }
    r = ninja_client.post(
        "event/",
        json=data,
        content_type="application/json",
        headers={"AUTHORIZATION": f"Bearer {single_user_api_token.api_token}"},
    )

    assert r.status_code == 200

    event_created = r.json()

    event = Event.objects.get(id=event_created["id"])

    data["event"]["name"] = "test edit"

    r = ninja_client.put(
        f"event/{event.id}/",
        json=data["event"],
        content_type="application/json",
        headers={"AUTHORIZATION": f"Bearer {single_user_api_token.api_token}"},
    )

    assert r.status_code == 200
    event_updated = r.json()
    event = Event.objects.get(id=event_updated["id"])

    assert event.name == "test edit"
    assert "http" in event_updated["edit_link"]
    assert "://" in event_updated["edit_link"]
    assert "/event/update" in event_updated["edit_link"]
