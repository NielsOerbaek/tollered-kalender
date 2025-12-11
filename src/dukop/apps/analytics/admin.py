from django.contrib import admin

from . import models


@admin.register(models.EventDailySummary)
class EventDailySummaryAdmin(admin.ModelAdmin):
    list_display = ("event", "date", "total_visits")
    search_fields = ("event__name",)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        qs = qs.select_related("event")
        return qs

    def has_change_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False


@admin.register(models.EventSummary)
class EventSummaryAdmin(admin.ModelAdmin):
    list_display = ("event", "modified", "total_visits")
    search_fields = ("event__name",)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        qs = qs.select_related("event")
        return qs

    def has_change_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False
