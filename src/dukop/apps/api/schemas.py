from datetime import datetime

from django.contrib.sites.shortcuts import get_current_site
from django.urls import reverse
from ninja import Schema


class GroupOut(Schema):
    id: int
    name: str
    description: str
    street: str = None
    city: str = None
    zip_code: str = None


class LocationOut(GroupOut):
    pass


class EventTimeIn(Schema):
    start: datetime = None
    end: datetime = None
    description: str = ""
    is_cancelled: bool = False


class EventOut(Schema):
    """
    This schema is used for fetching events for display.
    """

    id: int
    name: str
    short_description: str
    description: str
    slug: str
    host: GroupOut = None
    location: LocationOut = None
    get_display_host: str = None
    published: bool = False
    online: bool
    location_tba: bool
    is_cancelled: bool
    venue_name: str = None
    street: str = None
    city: str = None
    zip_code: str = None
    display_owner_user: bool = False
    edit_link: str = None

    def set_edit_link(self, request):
        site = get_current_site(request)
        protocol = "http" if request and not request.is_secure() else "https"
        self.edit_link = f"{protocol}://{site.domain}" + reverse(
            "calendar:event_update", kwargs={"pk": self.id}
        )


class EventIn(Schema):
    """
    This schema is used for fetching events for display.
    """

    published: bool = False
    name: str
    short_description: str
    description: str
    host_id: int = None
    location_id: int = None
    online: bool
    location_tba: bool = False
    is_cancelled: bool = False
    venue_name: str = None
    street: str = None
    city: str = None
    zip_code: str = None
    display_owner_user: bool = False


class EventImageIn(Schema):

    event_id: int


class EventImageOut(Schema):
    id: int
    event_id: int
