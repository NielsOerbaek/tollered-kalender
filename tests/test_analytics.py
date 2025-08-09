import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from dukop.apps.analytics.models import EventVisit, Visit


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

    EventVisit.objects.create(event=single_event, created=today, visit=visits[0])
    EventVisit.objects.create(event=single_event, created=yesterday, visit=visits[1])

    visits = EventVisit.summarize(single_event, from_date=yesterday, to_date=today)

    print(visits)

    assert False
