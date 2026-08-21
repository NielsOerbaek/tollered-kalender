import uuid
from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from django.contrib.auth.models import AnonymousUser
from django.urls import reverse
from django.utils import timezone
from freezegun import freeze_time

from tollered.apps.calendar.views import EventDetailView
from tollered.apps.analytics.models import (
    EventVisit,
    Visit,
    EventDailySummary,
    EventSummary,
)
from tollered.apps.analytics.middleware import analytics_middleware


class SessionMock(dict):
    def save(self):
        pass

    def _get_or_create_session_key(self):
        return uuid.uuid4().hex


@pytest.mark.django_db()
def test_analytics_middleware(rf, single_event, default_sphere):  # noqa
    def visit_event():
        request = rf.get(
            reverse("calendar:event_detail", kwargs={"pk": single_event.pk}),
        )
        # Moch the Sphere middleware
        request.sphere = default_sphere
        # Mock the session middleware
        request.session = SessionMock()
        # Mock auth middleware
        request.user = AnonymousUser()
        # Mock htmx middleware
        request.htmx = MagicMock()

        def get_response(_request):
            return EventDetailView.as_view()(_request, slug=single_event.slug)

        response = analytics_middleware(get_response)(request)
        assert response.status_code == 200

        visit = Visit.objects.last()
        assert visit.created.date() == timezone.now().date()
        assert visit.language_code == "en"
        assert visit.sphere == default_sphere
        return visit

    # Visit an event
    with freeze_time("2025-01-01"):
        visit1 = visit_event()
        assert EventVisit.objects.filter(event=single_event, visit=visit1).count() == 1
    # Come back the next day, assert that it's NOT the same visit that's counted
    with freeze_time("2025-01-02"):
        visit2 = visit_event()
        assert visit1.id != visit2.id
        assert EventVisit.objects.filter(event=single_event).count() == 2
        assert EventVisit.objects.filter(event=single_event, visit=visit2).count() == 1
        assert (
            EventVisit.objects.filter(
                event=single_event, created__date=timezone.now().date()
            ).count()
            == 1
        )


@pytest.mark.django_db()
def test_summarize_visits(single_event, default_sphere):  # noqa
    today = timezone.now()
    yesterday = today - timedelta(days=1)
    visits = []

    for __ in range(3):
        visits.append(
            Visit.objects.create(
                visitor_hash=uuid.uuid4(),
                language_code="en",
                sphere=default_sphere,
            )
        )

    # Create 3 distinct visits
    with freeze_time(today):
        EventVisit.objects.create(event=single_event, visit=visits[0])
    with freeze_time(yesterday):
        EventVisit.objects.create(event=single_event, visit=visits[1])
        EventVisit.objects.create(event=single_event, visit=visits[2])

    visits = EventVisit.summarize(from_date=yesterday, to_date=today)

    assert len(visits) == 2
    assert visits[0]["visit_count"] == 2

    new_days_added = EventVisit.summary_to_daily(from_date=yesterday, to_date=today)

    assert new_days_added
    assert EventDailySummary.objects.all().count() == 2

    # It's idempotent, so we can run it again
    new_days_added = EventVisit.summary_to_daily(from_date=yesterday, to_date=today)
    assert not new_days_added
    assert EventDailySummary.objects.all().count() == 2


@pytest.mark.django_db()
def test_summarize_totals(single_event, default_sphere):  # noqa
    today = timezone.now()
    yesterday = today - timedelta(days=1)
    day_before_yesterday = today - timedelta(days=2)
    way_back = today - timedelta(days=3)
    visits = []

    for __ in range(10):
        visits.append(
            Visit.objects.create(
                visitor_hash=uuid.uuid4(),
                language_code="en",
                sphere=default_sphere,
            )
        )

    # Create visits
    with freeze_time(today):
        EventVisit.objects.create(event=single_event, visit=visits[0])
    with freeze_time(yesterday):
        EventVisit.objects.create(event=single_event, visit=visits[1])
        EventVisit.objects.create(event=single_event, visit=visits[2])
    with freeze_time(day_before_yesterday):
        EventVisit.objects.create(event=single_event, visit=visits[3])
        EventVisit.objects.create(event=single_event, visit=visits[4])

    # These should NOT be summarized
    with freeze_time(way_back):
        EventVisit.objects.create(event=single_event, visit=visits[5])
        EventVisit.objects.create(event=single_event, visit=visits[6])
        EventVisit.objects.create(event=single_event, visit=visits[7])

    # Do the summary
    EventVisit.summary_to_total(from_date=yesterday, to_date=today, verbose=True)
    assert EventSummary.objects.get(event=single_event).total_visits == 3

    # Do the summary with more dates, this is not idempotent, so we get 8 visits now
    EventVisit.summary_to_total(
        from_date=day_before_yesterday, to_date=today, verbose=True
    )
    assert EventSummary.objects.get(event=single_event).total_visits == 8

    # See if we can add a previous summary on top
    EventVisit.summary_to_total(from_date=way_back, to_date=way_back, verbose=True)
    assert EventSummary.objects.get(event=single_event).total_visits == 11
