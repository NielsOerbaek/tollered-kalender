from django.contrib import admin
from django.db.models import Count, Q
from django.utils import timezone

from dukop.apps.calendar.models import OpeningHours
from dukop.apps.calendar.models import Recurrence

from . import models


class OpeningHoursInline(admin.TabularInline):
    model = OpeningHours
    fields = ["weekday", "opens", "closes"] + [
        x[0] for x in Recurrence.RECURRENCE_TYPES
    ]


@admin.register(models.Group)
class GroupAdmin(admin.ModelAdmin):
    list_display = ("name", "event_count", "deactivated", "is_restricted")
    list_filter = (
        "is_restricted",
        "deactivated",
    )
    search_fields = ("name",)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        now = timezone.now()
        qs = qs.annotate(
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


@admin.register(models.Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ("name", "event_count", "deactivated", "is_restricted")
    list_filter = (
        "is_restricted",
        "deactivated",
    )
    search_fields = ("name",)
    inlines = [OpeningHoursInline]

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
