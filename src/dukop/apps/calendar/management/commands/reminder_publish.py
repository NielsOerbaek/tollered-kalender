"""
Remind owners that have an unpublished future event
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from dukop.apps.calendar import models
from dukop.apps.users.email import UserEventPublishReminder


class Command(BaseCommand):
    help = "Cleans up the calendar"

    @transaction.atomic
    def handle(self, *args, **options):
        reminder_threshold = 14
        threshold = timezone.now() - timedelta(days=reminder_threshold)
        to_remind = models.Event.objects.filter(
            deleted=False,
            created__gte=threshold,
            published=False,
            times__start__gte=timezone.now(),
        ).exclude(
            owner_user=None,
            publish_reminders_sent__gte=1,
        )
        print("Starting calendar publish reminder job")
        print("Reminding {} unpublished events".format(to_remind.count()))

        for event in to_remind:
            mail = UserEventPublishReminder(
                user=event.owner_user, context={"event": event}
            )
            mail.send()
            event.publish_reminders_sent = (event.publish_reminders_sent or 0) + 1
            event.save()

        print("Done")
