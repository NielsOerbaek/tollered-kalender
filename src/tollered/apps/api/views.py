from io import BytesIO
from typing import List

from django.core.files.base import ContentFile
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from tollered.apps.calendar.models import Event
from tollered.apps.calendar.models import EventImage
from tollered.apps.calendar.models import EventTime
from tollered.apps.calendar.models import Sphere
from tollered.apps.users.models import Group
from tollered.apps.users.models import Location
from tollered.apps.users.models import UserApiToken
from ninja import File
from ninja import NinjaAPI
from ninja import UploadedFile
from ninja.errors import ValidationError
from ninja.pagination import paginate
from ninja.security import HttpBearer
from PIL import Image

from . import schemas


api = NinjaAPI(version="1.0.0", urls_namespace="tollered-api")


class InvalidToken(Exception):
    pass


class ExpiredToken(Exception):
    pass


@api.exception_handler(InvalidToken)
def on_invalid_token(request, exc):
    return api.create_response(
        request, {"detail": "Invalid token supplied"}, status=401
    )


@api.exception_handler(ExpiredToken)
def on_expired_token(request, exc):
    return api.create_response(request, {"detail": "Token expired"}, status=401)


class AuthBearer(HttpBearer):
    def authenticate(self, request, token):
        try:
            token = UserApiToken.objects.get(
                api_token=token,
                revoked=False,
            )
        except UserApiToken.DoesNotExist:
            raise InvalidToken
        if token.expiry and token.expiry >= timezone.now():
            raise ExpiredToken
        return token


def validate_times(times):
    if not times:
        raise ValidationError("Please add event times")

    for time in times:
        if time.end and time.start > time.end:
            raise ValidationError("Event start after event end")
        if not time.end:
            raise ValidationError("No event time end")
        if not time.start:
            raise ValidationError("No event time start")
        if time.start < timezone.now():
            raise ValidationError("Event start not in future")


def validate_event(event):
    if not event.name:
        raise ValidationError("No event name")
    if not (
        event.location_id or event.online or event.venue_name or event.location_tba
    ):
        raise ValidationError(
            "No event location specified. Please specify location_id, "
            "online, venue_name or location_tba"
        )
    if event.location_tba and (event.location_id or event.online or event.venue_name):
        raise ValidationError("location_tba is true but also specified")


@api.put("/event/{event_pk}/", auth=AuthBearer())
def update_event(request, event_pk: int, event: schemas.EventIn):
    """
    Gets an event that can be administered by the API token.
    """
    token = request.auth
    event_qs = Event.objects.owned_by_user(token.user)

    updated_fields = event.dict()

    event = get_object_or_404(event_qs, pk=event_pk)

    if updated_fields["origin_sphere_id"]:
        if event.origin_sphere_id != updated_fields["origin_sphere_id"]:
            raise ValidationError("Not allowed to change origin sphere currently.")

    if updated_fields["location_id"]:
        try:
            location = Location.objects.user_can_add_event(token.user).get(
                id=updated_fields["location_id"]
            )
        except Location.DoesNotExist:
            raise ValidationError("Invalid location_id")
    if updated_fields["host_id"]:
        try:
            host = Group.objects.user_can_add_event(token.user).get(
                id=updated_fields["host_id"]
            )
        except Group.DoesNotExist:
            raise ValidationError("Invalid host_id")

    event.owner_user = token.user
    event.host = host
    event.location = location

    for k, v in updated_fields.items():
        setattr(event, k, v)

    event.save()

    event_out = schemas.EventOut.from_orm(event)
    event_out.set_edit_link(request)
    return event_out


@api.get("/event/{event_pk}/", auth=AuthBearer())
def get_event(request, event_pk: int):
    """
    Gets an event that can be administered by the API token.
    :param request:
    :param event_pk:
    :return:
    """
    token = request.auth
    event_qs = Event.objects.owned_by_user(token.user)

    event = get_object_or_404(event_qs, pk=event_pk)
    event_out = schemas.EventOut.from_orm(event)
    event_out.set_edit_link(request)
    return event_out


@api.post("/event/", auth=AuthBearer())
@transaction.atomic
def create_event(  # noqa: max-complexity=12
    request, event: schemas.EventIn, times: List[schemas.EventTimeIn] = []
):
    token = request.auth

    validate_times(times)
    validate_event(event)

    location = None
    host = None
    if event.location_id:
        try:
            location = Location.objects.user_can_add_event(token.user).get(
                id=event.location_id
            )
        except Location.DoesNotExist:
            raise ValidationError("Invalid location_id")
    if event.host_id:
        try:
            host = Group.objects.user_can_add_event(token.user).get(id=event.host_id)
        except Group.DoesNotExist:
            raise ValidationError("Invalid host_id")

    if event.origin_sphere_id:
        try:
            sphere = Sphere.objects.get(id=event.origin_sphere_id)
        except Sphere.DoesNotExist:
            raise ValidationError("Invalid origin_sphere_id")

    event_fields = event.dict()
    event_fields["origin_sphere"] = sphere
    event_fields["owner_user"] = token.user
    event_fields["host"] = host
    event_fields["location"] = location

    event = Event.objects.create(**event_fields)

    event.spheres.add(sphere)

    for time in times:
        EventTime.objects.create(
            event=event,
            start=time.start,
            end=time.end,
            description=time.description,
            is_cancelled=time.is_cancelled,
        )

    event_out = schemas.EventOut.from_orm(event)
    event_out.set_edit_link(request)
    return event_out


@api.post("/event_image/{event_id}/", auth=AuthBearer())
@transaction.atomic
def create_event_image(
    request,
    event_id: int,
    image: UploadedFile = File(...),
):
    token = request.auth

    event = get_object_or_404(Event.objects.owned_by_user(token.user), id=event_id)

    try:
        img = Image.open(image)
    except Exception:
        raise ValidationError(
            f"Please add an image of type jpeg, png or gif, not {image.name}"
        )

    buffer = BytesIO()
    try:
        img.save(fp=buffer, format=image.name.split(".")[-1])
    except IndexError:
        raise ValidationError(
            f"Please use a clear file name extention, not {image.name}"
        )

    event_image = EventImage.objects.create(
        event=event,
        image=ContentFile(buffer.getvalue(), name=image.name),
    )

    return schemas.EventImageOut.from_orm(event_image)


@api.get("/groups", auth=AuthBearer(), response=List[schemas.GroupOut])
@paginate
def list_groups(request):
    """
    Gets a list of groups that user is a member of
    :param request:
    :return:
    """
    token = request.auth
    return token.user.tollered_groups.all()


@api.get("/locations", auth=AuthBearer(), response=List[schemas.LocationOut])
@paginate
def list_locations(request):
    """
    Gets a list of groups that user is a member of
    :param request:
    :return:
    """
    token = request.auth
    return Location.objects.filter(members=token.user)
