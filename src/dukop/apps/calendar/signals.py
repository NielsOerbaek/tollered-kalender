from django.db.models.signals import post_delete
from django.db.models.signals import post_save
from django.db.models.signals import pre_save
from django.dispatch import receiver
from django.urls import reverse
from django_nyt.utils import notify

from . import models
from . import notifications
from .models import EventImage


@receiver(post_save, sender=models.Event)
def event_published(**kwargs):
    event = kwargs.get("instance")
    original_values = getattr(event, "original_values", {})

    if event.published_on != original_values.get("published_on"):

        if hasattr(event, "skip_admin_notifications"):
            return

        for sphere in event.spheres.all():
            notifications_created = notify(
                "Event published",
                key=notifications.NOTIFICATION_EVENT_SPHERE_ADMIN_PUBLISHED.format(
                    sphere_id=sphere.id
                ),
                target_object=event,
                url=reverse("calendar:event_detail", kwargs={"pk": event.id}),
                filter_exclude={"settings__user__is_staff": False},
            )
            for notification in notifications_created:
                models.EventNotification.objects.create(
                    notification=notification,
                    event=event,
                )


@receiver(post_save, sender=models.Event)
def event_unlisted(**kwargs):
    event = kwargs.get("instance")
    original_values = getattr(event, "original_values", {})

    if event.unlisted and not original_values.get("unlisted"):

        if hasattr(event, "skip_admin_notifications"):
            return

        for sphere in event.spheres.all():
            notifications_created = notify(
                f"Event unlisted: {event.name}",
                key=notifications.NOTIFICATION_EVENT_SPHERE_ADMIN_UNLISTED.format(
                    sphere_id=sphere.id
                ),
                target_object=event,
                url=reverse("calendar:event_detail", kwargs={"pk": event.id}),
                filter_exclude={"settings__user__is_staff": False},
            )
            for notification in notifications_created:
                models.EventNotification.objects.create(
                    notification=notification,
                    event=event,
                )


@receiver(post_delete, sender=EventImage)
def post_save_image(sender, instance, *args, **kwargs):
    """Clean Old Image file"""
    try:
        instance.image.delete(save=False)
    except OSError:
        pass


@receiver(pre_save, sender=EventImage)
def pre_save_image(sender, instance, *args, **kwargs):
    """instance old image file will delete from os"""
    if not instance.id:
        return
    old_img = instance.__class__.objects.get(id=instance.id).image.path
    try:
        new_img = instance.image.path
    except OSError:
        new_img = None
    if new_img != old_img:
        import os

        if os.path.exists(old_img):
            os.remove(old_img)
