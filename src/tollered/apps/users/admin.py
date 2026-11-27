from django.contrib import admin, messages
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone
from django.utils.translation import gettext as _

from tollered.apps.calendar.models import OpeningHours
from tollered.apps.calendar.models import Recurrence

from . import models


class OpeningHoursInline(admin.TabularInline):
    model = OpeningHours
    fields = ["weekday", "opens", "closes"] + [
        x[0] for x in Recurrence.RECURRENCE_TYPES
    ]


@admin.register(models.Group)
class GroupAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "group_type",
        "event_count",
        "deactivated",
        "is_restricted",
    )
    list_filter = (
        "is_restricted",
        "deactivated",
    )
    search_fields = ("name",)

    actions = ["set_deactivated", "set_activated"]

    @admin.action(description="Deactivate selected groups")
    def set_deactivated(self, request, queryset):
        result = queryset.update(deactivated=True)
        messages.success(
            request, _("{result} groups deactivated").format(result=result)
        )

    @admin.action(description="Activate selected groups")
    def set_activated(self, request, queryset):
        result = queryset.update(deactivated=False)
        messages.success(request, _("{result} groups activated").format(result=result))

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        now = timezone.now()
        qs = qs.annotate(
            # A Location is a Group with a child row, so both kinds appear
            # in this changelist. Label them rather than hide the locations:
            # EventAdmin autocompletes "host" and "owner_group" through this
            # queryset, and a location is allowed to host events.
            #
            # TODO: still reads as odd to the client -- Nils R-D, 2026-11-20:
            # "det är märkligt att 'platser' havner under 'grupper' når man har
            # oprettet et nyt sted". So the Typ column (group_type below) made
            # this changelist readable without making it obvious, and #6 is not
            # really closed. Note the front end does split the two properly, in
            # calendar/group/dashboard.html via GroupQuerySet.groups_only() and
            # .locations() -- worth checking which of the two surfaces he meant
            # before changing anything here.
            is_location=Exists(models.Location.objects.filter(pk=OuterRef("pk"))),
            active_hosts=Count(
                "events",
                filter=Q(events__published=True)
                & (Q(events__times__start__gte=now) | Q(events__times__end__gte=now)),
                distinct=True,
            ),
            active_locations=Count(
                "location__events_here",
                filter=Q(location__events_here__published=True)
                & (
                    Q(location__events_here__times__start__gte=now)
                    | Q(location__events_here__times__end__gte=now)
                ),
                distinct=True,
            ),
            group_owned_events=Count(
                "owned_events",
                filter=Q(owned_events__published=True)
                & (
                    Q(owned_events__times__start__gte=now)
                    | Q(owned_events__times__end__gte=now)
                ),
                distinct=True,
            ),
        )

        return qs

    @admin.display(description="Upcoming published events")
    def event_count(self, instance):
        return (
            instance.active_hosts
            + instance.active_locations
            + instance.group_owned_events
        )

    @admin.display(description=_("Type"), ordering="is_location")
    def group_type(self, instance):
        return _("Location") if instance.is_location else _("Group")


@admin.register(models.Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ("name", "event_count", "deactivated", "is_restricted")
    list_filter = (
        "is_restricted",
        "deactivated",
    )
    search_fields = ("name",)
    inlines = [OpeningHoursInline]

    actions = ["set_deactivated", "set_activated"]

    @admin.action(description="Deactivate selected locations")
    def set_deactivated(self, request, queryset):
        result = queryset.update(deactivated=True)
        messages.success(
            request, _("{result} locations deactivated").format(result=result)
        )

    @admin.action(description="Activate selected groups")
    def set_activated(self, request, queryset):
        result = queryset.update(deactivated=False)
        messages.success(
            request, _("{result} locations activated").format(result=result)
        )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        now = timezone.now()
        qs = qs.annotate(
            active_locations=Count(
                "events_here",
                filter=Q(events_here__published=True)
                & (
                    Q(events_here__times__start__gte=now)
                    | Q(events_here__times__end__gte=now)
                ),
                distinct=True,
            ),
        )

        return qs

    @admin.display(description="Upcoming published events")
    def event_count(self, instance):
        return instance.active_locations


class UserApiTokenInline(admin.TabularInline):
    model = models.UserApiToken
    readonly_fields = ["api_token"]


@admin.register(models.User)
class UserAdmin(admin.ModelAdmin):
    search_fields = (
        "email",
        "nick",
    )
    list_display = (
        "get_display_name",
        "email",
    )
    list_filter = (
        "is_staff",
        "is_superuser",
    )
    inlines = [UserApiTokenInline]
