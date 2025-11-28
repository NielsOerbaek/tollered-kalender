from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from dukop.apps.analytics.models import EventVisit, EventSummary


class Command(BaseCommand):
    help = "Summarize calendar statistics."

    def add_arguments(self, parser):
        # parser.add_argument(
        #     "--overwrite",
        #     action="store_true",
        #     help="Overwrite any existing summaries.",
        # )
        parser.add_argument(
            "--lookback-days",
            type=int,
            default=1,  # Running the management command should just generate 1 day of summaries
            help="Number of days to go backwards.",
        )
        parser.add_argument(
            "--trim-visits",
            action="store_true",
            help="Trim visits older than (days).",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        print("Starting calendar summary job...")
        lookback_days = options["lookback_days"]
        trim_visits = options["trim_visits"]

        yesterday = timezone.now().date() - timedelta(days=1)
        from_date = yesterday - timedelta(days=lookback_days)

        # Daily stats
        EventVisit.summary_to_daily(
            from_date=from_date, to_date=yesterday, verbose=True
        )

        # Total stats
        summaries = EventVisit.summarize(from_date, yesterday)
        for event_summary in summaries:
            print(f"Summarizing Event ID {event_summary['event_id']}")
            summary, __ = EventSummary.objects.get_or_create(
                event_id=event_summary["event_id"]
            )
            summary.total_visits += event_summary["visit_count"]
            summary.save()

        # Finally, purge the visits
        # This is not possible to skip, since it would be re-counting these objects again later.
        if trim_visits:
            print("Deleting visits that were summarized.")
            EventVisit.objects.filter(
                created__date__gte=from_date, created__date__lte=yesterday
            ).delete()

        print("Summary job done.")
