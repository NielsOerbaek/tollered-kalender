from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from dukop.apps.analytics.models import EventVisit, Visit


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
        lookback_days = options["lookback_days"]
        trim_visits = options["trim_visits"]

        yesterday = timezone.now().date() - timedelta(days=1)
        from_date = yesterday - timedelta(days=lookback_days)

        print(f"Starting calendar summary job from {from_date} to {yesterday}")

        # Daily stats
        new_days_added = EventVisit.summary_to_daily(
            from_date=from_date, to_date=yesterday, verbose=True
        )

        # Total stats: This is not exact, just prevents us from running the command twice on
        # the same dates and doubling the totals by mistake.
        if new_days_added:
            EventVisit.summary_to_total(from_date, yesterday, verbose=True)
        else:
            print("Already summarized these days, skipping totals.")

        # Finally, purge the visits
        # This is not possible to skip, since it would be re-counting these objects again later.
        if trim_visits:
            print("Deleting visits that were summarized.")
            EventVisit.objects.filter(
                created__date__gte=from_date, created__date__lte=yesterday
            ).delete()
            Visit.clear_old_visits()
        else:
            print(
                f"Did not delete the visits. But if you think it looks good, run this:"
                f"EventVisit.objects.filter("
                f"created__date__gte='{from_date}', created__date__lte='{yesterday}'"
                f").delete()"
            )

        print("Summary job done.")
