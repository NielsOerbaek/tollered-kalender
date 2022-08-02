from django.db.models.signals import post_delete
from django.db.models.signals import post_save
from django.db.models.signals import pre_save
from django.dispatch import receiver
from dukop.apps.users import email
from dukop.apps.users.models import User

from . import models
from .models import EventImage


@receiver(post_save, sender=models.Event)
def event_published(**kwargs):
    event = kwargs.get("instance")
    original_values = getattr(event, "original_values", {})

    if event.published_on != original_values.get("published_on"):

        if hasattr(event, "skip_admin_notifications"):
            return
        admins = {}
        for sphere in event.spheres.all():
            for user in sphere.admins.filter(is_active=True):
                admins[user.id] = user

        if event.spheres.all().count() == 0:
            admins = {
                user.id: user
                for user in User.objects.filter(is_superuser=True, is_active=True)
            }

        for user in admins.values():
            mail = email.AdminEventPublished(user=user, context={"event": event})
            mail.send()


@receiver(post_save, sender=models.Event)
def event_unlisted(**kwargs):
    event = kwargs.get("instance")
    original_values = getattr(event, "original_values", {})

    if event.unlisted and not original_values.get("unlisted"):

        if hasattr(event, "skip_admin_notifications"):
            return
        admins = {}
        for sphere in event.spheres.all():
            for user in sphere.admins.filter(is_active=True):
                admins[user.id] = user

        if event.spheres.all().count() == 0:
            admins = {
                user.id: user
                for user in User.objects.filter(is_superuser=True, is_active=True)
            }

        for user in admins.values():
            mail = email.AdminEventUnlisted(user=user, context={"event": event})
            mail.send()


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
