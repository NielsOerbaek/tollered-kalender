from datetime import datetime
from typing import Optional

from django.contrib.sites.shortcuts import get_current_site
from django.urls import reverse
from ninja import Schema


class GroupOut(Schema):
    id: int
    name: str
    description: str
    street: Optional[str] = None
    city: Optional[str] = None
    zip_code: Optional[str] = None


class LocationOut(GroupOut):
    pass


class EventTimeIn(Schema):
    start: Optional[datetime] = None
    end: Optional[datetime] = None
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
    host: Optional[GroupOut] = None
    location: Optional[LocationOut] = None
    get_display_host: Optional[str] = None
    published: bool = False
    online: bool
    location_tba: bool
    is_cancelled: bool
    venue_name: Optional[str] = None
    street: Optional[str] = None
    city: Optional[str] = None
    zip_code: Optional[str] = None
    display_owner_user: bool = False
    edit_link: Optional[str] = None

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
    origin_sphere_id: int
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
