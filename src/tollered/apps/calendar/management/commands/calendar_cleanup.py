from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from tollered.apps.calendar import models
from sorl.thumbnail import delete


class Command(BaseCommand):
    help = "Removes old events -- events that have not had any active times > 31 days."

    def add_arguments(self, parser):
        parser.add_argument(
            "--purge",
            action="store_true",
            help="Permanently delete stuff that was deleted > 30 days ago",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        print("Starting calendar cleanup job")
        threshold_days = 180
        threshold = timezone.now() - timedelta(days=threshold_days)
        to_mark_deleted = (
            models.Event.objects.filter(deleted=False)
            .exclude(times__end__gte=threshold)
            .distinct()
        )

        print(
            (
                "Marking {} events deleted (> {} days since last scheduled " "time)"
            ).format(to_mark_deleted.count(), threshold_days)
        )

        to_mark_deleted.update(deleted=True, deleted_on=timezone.now())

        if options.get("purge"):
            threshold_days = 30
            threshold = timezone.now() - timedelta(days=threshold_days)
            to_delete = models.Event.objects.filter(
                deleted=True, deleted_on__lte=threshold
            )
            print("Purging {} events".format(to_delete.count()))

            for event in to_delete:
                for image in event.images.all():
                    print("Deleting image {}".format(image.pk))
                    delete(image.image)
                    image.delete()
                event.delete()

        print("Done")
