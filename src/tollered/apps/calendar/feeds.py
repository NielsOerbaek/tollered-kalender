import hashlib
import re
import uuid

import pytz
from django.contrib.syndication.views import Feed
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.urls.base import reverse
from django.utils import feedgenerator
from django.utils.decorators import method_decorator
from django.utils.feedgenerator import rfc2822_date
from django.utils.translation import gettext as _
from django.utils.xmlutils import UnserializableContentError
from django.views.decorators.cache import cache_page
from django_ical.views import ICalFeed
from ratelimit.decorators import ratelimit

from . import models


def strip_control_chars(func):
    """
    This decorator can be used to strip control chars from RSS feeds to avoid the
    UnserializableContentError because control characters are not supported in XML 1.0.
    """

    def wrapper(self, obj):
        result = func(self, obj)
        if result:
            return re.sub(r"[\x00-\x08\x0B-\x0C\x0E-\x1F]", "", result)
        else:
            return result

    return wrapper


class CachedICalFeed(ICalFeed):
    @method_decorator(ratelimit(key="ip", rate="12/h", method="ALL"))
    @method_decorator(cache_page(60 * 15))
    def __call__(self, request, *args, **kwargs):
        return super().__call__(request, *args, **kwargs)


class CachedFeed(Feed):
    @method_decorator(ratelimit(key="ip", rate="12/h", method="ALL"))
    @method_decorator(cache_page(60 * 15))
    def __call__(self, request, *args, **kwargs):
        return super().__call__(request, *args, **kwargs)


class EventFeed(CachedICalFeed):
    """
    A simple event calender
    """

    product_id = "-//tollered.raakode.dk//Tollereds kalender//SV"
    timezone = "UTC"

    def get_object(self, request, *args, **kwargs):
        """
        This gets the primary object that the feed revolves around. For instance:
         * A venue
         * A sphere
         * A group
         * etc...
        """
        self.request = request
        sphere_id = kwargs.get("sphere_id")
        if sphere_id:
            return get_object_or_404(models.Sphere, pk=sphere_id)
        return None

    def file_name(self, obj):
        if obj:
            return "{}.ics".format(obj.slug)
        return "tollereds-kalender.ics"

    def title(self, obj):
        if obj:
            return _("Tollereds kalender for {}").format(obj.name)
        else:
            return _("Upcoming events in Tollered")

    def items(self, obj):
        event_times = models.EventTime.objects.active().select_related("event")
        if obj:
            event_times = event_times.filter(
                Q(event__spheres=obj)
                | Q(event__spheres__metaspheres=obj, event__spheres__hidden=False)
            )
        return event_times.future()

    @strip_control_chars
    def item_link(self, item):
        return item.event.share_link()

    @strip_control_chars
    def item_title(self, item):
        return item.event.name

    @strip_control_chars
    def item_description(self, item):
        return item.event.short_description + _("\n\nRead more: {}").format(
            self.item_link(item)
        )

    def item_start_datetime(self, item):
        return item.start.astimezone(pytz.timezone("UTC"))

    def item_end_datetime(self, item):
        return item.end.astimezone(pytz.timezone("UTC")) if item.end else None

    def item_location(self, item):
        location = item.event.venue_name or ""
        if item.event.street:
            location += "\n" + item.event.street
        if item.event.city:
            location += "\n" + item.event.city
        if item.event.zip_code:
            location += " " + item.event.zip_code
        return location

    def item_guid(self, item):
        """Returns a consistent UUID based on the ID of the event"""
        m = hashlib.md5()
        m.update(str(item.id).encode("utf-8"))
        return uuid.UUID(m.hexdigest())


class EventFeedDetail(EventFeed):
    """
    Fetches just 1 event by PK
    """

    def get_object(self, request, *args, **kwargs):
        self.event_id = kwargs.get("event_id")
        self.event = get_object_or_404(models.Event.objects.active(), id=self.event_id)
        return super().get_object(request, *args, **kwargs)

    def file_name(self, obj):
        return "{}.ics".format(self.event.slug)

    def items(self, obj):
        event_times = super().items(obj)
        event_times = event_times.filter(event=self.event)
        return event_times


class TolleredEventRssGenerator(feedgenerator.Rss201rev2Feed):
    def add_item_elements(self, handler, item):
        # This missing replacement was causing UnserializableContentError because of certain entries in the item
        # dictionary. Not sure if this is the best place to replace them, but the decorator strip_control_chars
        # used for instance on get_description isn't working.
        for k, v in item.items():
            if isinstance(v, str):
                item[k] = re.sub(r"[\x00-\x08\x0B-\x0C\x0E-\x1F]", "", v)
        try:
            super().add_item_elements(handler, item)
        except UnserializableContentError as e:
            raise ValueError(f"This item is unfit for XML: {str(item)}") from e
        handler.addQuickElement("start_datetime", str(item["start_datetime"]))
        handler.addQuickElement("city", str(item["city"]))
        handler.addQuickElement("is_cancelled", str(item["is_cancelled"]))


class RssFeed(CachedFeed):
    feed_type = TolleredEventRssGenerator
    description_template = "calendar/feeds/future.html"

    def __init__(self, items_max=100, order_by=("start", "end")):
        self.items_max = items_max
        self.order_by = order_by

    def get_object(self, request, *args, **kwargs):
        """
        This gets the primary object that the feed revolves around. For instance:
         * A venue
         * A sphere
         * A group
         * etc...
        """
        self.request = request
        sphere_id = kwargs.get("sphere_id")
        if sphere_id:
            return get_object_or_404(models.Sphere, pk=sphere_id)
        return None

    def item_extra_kwargs(self, item):
        """
        Return an extra keyword arguments dictionary that is used with
        the `add_item` call of the feed generator.
        """
        return {
            "start_datetime": self.item_start_datetime(item),
            "end_datetime": self.item_end_datetime(item),
            "location": self.item_location(item),
            "city": self.item_city(item),
            "is_cancelled": self.item_is_cancelled(item),
        }

    def get_image_url(self, url):
        return self.request.build_absolute_uri(url)

    def item_enclosures(self, item):
        """
        See: https://stackoverflow.com/questions/60227116/django-rss-feed-add-image-to-description

        RSS feeds can only have one photo:
        https://www.rssboard.org/rss-profile#element-channel-item-enclosure
        """
        images = []

        # TODO: Annotate queryset with latest image URL and generate thumbnail from just the URL
        for image in item.event.images.all()[:1]:
            thumbnail = image.thumb(
                width=800, height=800, crop=None, image_format="JPEG"
            )
            images.append(
                feedgenerator.Enclosure(
                    self.get_image_url(thumbnail.url),
                    str(image.image.size),
                    "image/{}".format(thumbnail.name.split(".")[-1]),
                )
            )
        return images

    def title(self):
        if "-created" in self.order_by:
            return _("The latest {items_max} events in Tollered").format(
                items_max=self.items_max
            )
        return _("The next {items_max} events in Tollered").format(
            items_max=self.items_max
        )

    def description(self, obj):
        """
        obj: Needs to be a Sphere object
        """
        return _("RSS feed of the soonest upcoming events in Tollered")

    def items(self, obj):
        event_times = models.EventTime.objects.active().select_related("event")
        if obj:
            event_times = event_times.filter(
                Q(event__spheres=obj)
                | Q(event__spheres__metaspheres=obj, event__spheres__hidden=False)
            )
        return event_times.future().order_by(*self.order_by)[: self.items_max]

    def feed_url(self):
        return reverse("calendar:feed_rss")

    def feed_guid(self, obj):
        if obj:
            return obj.id
        else:
            return 1

    def link(self):
        return reverse("calendar:index")

    # COPYRIGHT NOTICE -- One of the following three is optional. The
    # framework looks for them in this order.

    feed_copyright = "CopyLeft"  # Hard-coded copyright notice.

    ttl = 600  # Hard-coded Time To Live.

    @strip_control_chars
    def item_link(self, item):
        return item.event.share_link()

    @strip_control_chars
    def item_title(self, item):
        return item.event.name

    @strip_control_chars
    def item_location(self, item):
        location = item.event.venue_name or ""
        if item.event.street:
            location += "\n" + item.event.street
        if item.event.city:
            location += "\n" + item.event.city
        if item.event.zip_code:
            location += " " + item.event.zip_code
        return location

    def item_is_cancelled(self, item):
        return item.event.is_cancelled

    @strip_control_chars
    def item_city(self, item):
        if item.event.city:
            city = item.event.city
        else:
            city = ""
        return city

    @strip_control_chars
    def item_author_name(self, item):
        return item.event.get_display_host()

    @strip_control_chars
    def item_description(self, item):
        return item.event.short_description

    def item_start_datetime(self, item):
        return rfc2822_date(item.start.astimezone(pytz.timezone("UTC")))

    def item_end_datetime(self, item):
        return (
            rfc2822_date(item.end.astimezone(pytz.timezone("UTC"))) if item.end else ""
        )

    def item_pubdate(self, item):
        """
        Takes an item, as returned by items(), and returns the item's
        pubdate.
        """
        return item.event.created

    def item_categories(self, item):
        """
        TODO: Once we have categories
        """
        return []
