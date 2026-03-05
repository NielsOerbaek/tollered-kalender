from django.contrib import admin
from django.template.defaultfilters import truncatewords
from django.utils.safestring import SafeText
from django.utils.translation import gettext_lazy as _

from . import models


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
