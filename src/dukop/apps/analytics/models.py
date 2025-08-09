import typing

from datetime import datetime

from django.db import models
from django.db.models.functions import TruncDate
from django.utils.translation import gettext_lazy as _


if typing.TYPE_CHECKING:
    from dukop.apps.calendar.models import Event


class EventVistQuerySet(models.QuerySet):
    def by_month(self, month_date: datetime.date):
        """Returns a queryset filtered by month of date"""
        return self.filter(created__month=month_date.month)

    def by_day(self, date: datetime.date):
        """Returns a queryset filtered by month of date"""
        return self.filter(created__date=date)


class Visit(models.Model):
    """
    A visit just records that someone was here, we don't analyze where they were
    from or there browser etc. Just stuff that we can very quickly analyze.
    """

    visitor_hash = models.CharField(max_length=64)
    created = models.DateTimeField(auto_now_add=True)
    last_visit = models.DateTimeField(auto_now=True)
    language_code = models.CharField(max_length=6)
    sphere = models.ForeignKey("calendar.Sphere", on_delete=models.CASCADE)


class EventVisit(models.Model):
    """
    A unique record of an event visit. We aren't so interested in more than
    the fact that the event was visited.
    """

    objects = EventVistQuerySet.as_manager()

    event = models.ForeignKey("calendar.Event", on_delete=models.CASCADE)
    visit = models.ForeignKey("Visit", on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)

    @staticmethod
    def summarize(event: "Event", from_date: datetime.date, to_date: datetime.date):
        visits = (
            EventVisit.objects.filter(
                event=event, created__date__gte=from_date, created__date__lte=to_date
            )
            .annotate(
                date=TruncDate("created"),
                visits_count=models.Count("visit"),
            )
            .values("event_id", "date", "visits_count")
        )
        return visits

    class Meta:
        unique_together = ("event", "visit")


class EventSummary(models.Model):
    event = models.ForeignKey("calendar.Event", on_delete=models.CASCADE)
    total_visits = models.PositiveSmallIntegerField(default=0)


class EventDailySummary(models.Model):
    event = models.ForeignKey("calendar.Event", on_delete=models.CASCADE)
    total_visits = models.PositiveSmallIntegerField(default=0)
    date = models.DateField()


class SphereSummary(models.Model):
    sphere = models.ForeignKey("calendar.Sphere", on_delete=models.CASCADE)
    total_visits = models.PositiveSmallIntegerField(default=0)


class SphereDailySummary(models.Model):
    sphere = models.ForeignKey("calendar.Sphere", on_delete=models.CASCADE)
    total_visits = models.PositiveSmallIntegerField(default=0)
    date = models.DateField()


class SphereMonthlySummary(models.Model):
    sphere = models.ForeignKey("calendar.Sphere", on_delete=models.CASCADE)
    total_visits = models.PositiveSmallIntegerField(default=0)
    date = models.DateField(
        help_text=_("Day on which the summary was made (last day of month=full month)")
    )
