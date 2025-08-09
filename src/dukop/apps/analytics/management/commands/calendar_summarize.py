from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    help = "Summarize calendar statistics."

    def add_arguments(self, parser):
        parser.add_argument(
            "--overwrite",
            action="store_true",
            help="Overwrite any existing summaries.",
        )
        parser.add_argument(
            "--lookback-days",
            type=int,
            help="Number of days to go backwards.",
        )
        parser.add_argument(
            "--trim-old-visits-older-than",
            type=int,
            help="Trim visits older than (days).",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        print("Starting calendar summary job")

        # Daily stats

        # Monthly stats
