"""
Remind owners that have an unpublished future event
"""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils import translation
from tollered.apps.calendar import models
from tollered.apps.users.email import UserEventPublishReminder


class Command(BaseCommand):
    help = "Cleans up the calendar"

    def add_arguments(self, parser):
        parser.add_argument(
            "--mock-send",
            action="store_true",
            help="Mocks the actual sending",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        mock_send = options["mock_send"]
        reminder_threshold = 60
        threshold = timezone.now() - timedelta(minutes=reminder_threshold)
        to_remind = models.Event.objects.filter(
            deleted=False,
            created__lte=threshold,
            published=False,
            times__start__gte=timezone.now(),
        ).exclude(
            Q(owner_user=None)
            | Q(publish_reminders_sent__gte=1)
            | Q(owner_user__email=None)
            | Q(owner_user__email="")
        )
        print("Starting calendar publish reminder job")
        print("Reminding {} unpublished events".format(to_remind.count()))

        for event in to_remind:
            translation.activate(
                event.owner_user.language_code or settings.LANGUAGE_CODE
            )
            mail = UserEventPublishReminder(
                user=event.owner_user, context={"event": event}
            )
            if mock_send:
                print(
                    "Would be sending to: {} <{}>".format(
                        event.owner_user, event.owner_user.email
                    )
                )
                print(mail.get_body())
            else:
                mail.send()
                event.publish_reminders_sent = (event.publish_reminders_sent or 0) + 1
                event.save()

        print("Done")
