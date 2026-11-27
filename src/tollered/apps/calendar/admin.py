from django.contrib import admin
from django.contrib import messages
from django.core.cache import cache
from django.template.defaultfilters import truncatewords
from django.utils.safestring import SafeText
from django.utils.translation import gettext_lazy as _

from . import models


#: Fields that together make up a postal address on an Event. Kept in one
#: place because they are denormalised -- removing the Location an event
#: points at does not touch these, which is how a private address survived
#: the event being deleted.
EVENT_ADDRESS_FIELDS = ("venue_name", "street", "zip_code", "city")


def scrub_event_address(event):
    """Blank an event's own address copy and unlink it from any venue."""
    for field in EVENT_ADDRESS_FIELDS:
        setattr(event, field, None)
    event.location = None
    event.location_tba = True
    # "modified" goes in explicitly: auto_now only fires for fields named in
    # update_fields, and the front page's template cache is keyed on the
    # latest modified timestamp, so leaving it untouched would keep serving
    # the old venue name for the length of that fragment's life.
    event.save(
        update_fields=list(EVENT_ADDRESS_FIELDS)
        + ["location", "location_tba", "modified"]
    )


class TagPropertyInlineAdmin(admin.TabularInline):
    model = models.TagProperty


@admin.register(models.Sphere)
class SphereAdmin(admin.ModelAdmin):
    inlines = [TagPropertyInlineAdmin]


class EventTimeInline(admin.TabularInline):
    model = models.EventTime
    raw_id_fields = ("recurrence",)


class EventImageInlineAdmin(admin.TabularInline):
    model = models.EventImage


class EventLinkInlineAdmin(admin.TabularInline):
    model = models.EventLink


class EventRecurrenceInlineAdmin(admin.TabularInline):
    model = models.EventRecurrence
    raw_id_fields = ("event_time_anchor",)


@admin.register(models.Event)
class EventAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "show_times",
        "venue_name",
        "short_description_truncated",
        "event_image",
        "tag_list",
        "created",
    )
    list_filter = (
        "spheres",
        "featured",
        "published",
        "deleted",
        "is_cancelled",
        "times__start",
        "tags",
    )
    autocomplete_fields = (
        "host",
        "location",
        "owner_user",
        "owner_group",
        "parent_event",
    )
    readonly_fields = ["created", "modified"]
    actions = ["remove_address"]

    @admin.action(description=_("Remove address details (privacy request)"))
    def remove_address(self, request, queryset):
        """
        Take a postal address off an event.

        For the case this instance actually hits: somebody puts on an event
        at their own house, types the street address in, and later wants it
        gone. Deleting the event is not enough -- it is a soft delete, so the
        row and its address stay, and if the address was also saved as a
        place it keeps a public page of its own.

        This clears the event's own copy and unlinks it from the venue. It
        deliberately does NOT touch the Location row: that may be the
        village hall, used by twenty other events. Use the matching action
        on Places for the venue itself, which says what it is about to
        affect first.
        """
        count = 0
        for event in queryset:
            scrub_event_address(event)
            count += 1
        # The iCal and RSS feeds are cache_page'd for 15 minutes and the front
        # page caches a fragment, so without this the address keeps being
        # served after it has been removed from the database. Cheap to clear:
        # the cache holds those feeds, one index fragment and the sphere list.
        cache.clear()
        messages.success(
            request,
            _(
                "Address removed from %(count)s event(s). If the address was "
                "also saved as a place, remove it under Places as well -- that "
                "page is public on its own."
            )
            % {"count": count},
        )

    inlines = [
        EventTimeInline,
        EventRecurrenceInlineAdmin,
        EventImageInlineAdmin,
        EventLinkInlineAdmin,
    ]
    search_fields = (
        "name",
        "venue_name",
    )

    @admin.display(description=_("short description"))
    def short_description_truncated(self, instance):
        return truncatewords(instance.short_description, 100)

    @admin.display(description=_("time(s)"))
    def show_times(self, instance):
        html = SafeText("<br>".join(str(time) for time in instance.times.all()))
        if not html:
            html = "None"
        return html

    @admin.display(description="Photo")
    def event_image(self, instance):
        image = instance.images.first()
        if image:
            return SafeText(
                """<img src="{}" alt="Event image" />""".format(image.thumb().url)
            )

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("tags")

    @admin.display(description="tags")
    def tag_list(self, obj):
        return ", ".join(o.name for o in obj.tags.all())


@admin.register(models.EventRecurrence)
class EventRecurrenceAdmin(admin.ModelAdmin):
    raw_id_fields = ("event", "event_time_anchor")
    list_display = ("event", "end")
    list_filter = ("end",)
    search_fields = ("event__name",)
