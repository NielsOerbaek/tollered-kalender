import calendar
import os
import random
import string
import uuid
from builtins import staticmethod
from datetime import datetime, timedelta
from functools import lru_cache

from django.conf import settings
from django.contrib.sites.models import Site
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import models
from django.db import transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.template.defaultfilters import truncatewords
from django.urls.base import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.formats import date_format
from django.utils.text import slugify
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from tollered.apps.calendar.utils import display_datetime
from tollered.apps.calendar.utils import display_time
from tollered.apps.calendar.utils import timedelta_fixed_time
from sorl.thumbnail import get_thumbnail
from taggit.managers import TaggableManager

from . import utils


def image_upload_to(instance, filename):
    ext = filename.split(".")[-1]
    if not ext:
        ext = "jpeg"
    filename = "%s.%s" % (uuid.uuid4(), ext)
    return os.path.join("uploads/events", filename)


def sluggify_instance(instance, ModelClass, name_field, slug_field):
    """
    Auto-populates a slug field if it isn't filled in.
    """
    if not instance.pk and not getattr(instance, slug_field, None):
        proposal = slugify(getattr(instance, name_field))[:50]

        def _proposal_exists():
            return ModelClass.objects.filter(**{slug_field: proposal}).exists()

        proposal_exists = _proposal_exists()
        while proposal_exists:
            to_append = "".join(
                random.choice(string.ascii_uppercase + string.digits) for _ in range(10)
            )
            proposal = proposal[:40] + to_append
            proposal_exists = _proposal_exists()
        setattr(instance, slug_field, proposal)


class EventQuerySet(models.QuerySet):
    def active(self, unlisted_except_owner=None):
        """Returns queryset of active events"""
        if unlisted_except_owner:
            return self.filter(
                Q(unlisted=False)
                | Q(
                    Q(owner_user=unlisted_except_owner)
                    | Q(owner_group__members=unlisted_except_owner)
                ),
                published=True,
                deleted=False,
            )
        else:
            return self.filter(published=True, deleted=False, unlisted=False)

    def future(self, truncate_time_today=True):
        """
        Selects all events that start in the future or haven't yet finished
        """
        if truncate_time_today:
            now = utils.get_now().replace(minute=0, hour=0, second=0)
        else:
            now = utils.get_now()
        return self.filter(Q(times__start__gte=now) | Q(times__end__gte=now)).distinct()

    def past(self, truncate_time_today=True):
        """
        Selects all irrelevant events, i.e. events that have ended
        """
        if truncate_time_today:
            now = utils.get_now().replace(minute=0, hour=0, second=0)
        else:
            now = utils.get_now()
        return self.filter(
            Q(times__start__lt=now) & (Q(times__end__lt=now) | Q(times__end=None))
        ).distinct()

    def owned_by_user(self, user):
        """
        Filters events that the user owns.

        Superusers: can edit everything.
        Sphere admins: can edit everything in a sphere
        Everyone: Can edit things they own or that is owned by a group they are in.
        """
        if not user.is_authenticated:
            return self.none()
        if user.is_superuser:
            return self.all()
        return self.filter(
            Q(owner_user=user) | Q(owner_group__members=user) | Q(spheres__admins=user)
        ).distinct()

    def editable_by_user(self, user):
        """
        Filters events that the user can edit.

        Superusers: can edit everything.
        Sphere admins: can edit everything in a sphere
        Everyone: Can edit things they own or that is owned by a group they are in.
        """
        if not user.is_authenticated:
            return self.none()
        if user.is_superuser:
            return self.all()
        return self.filter(
            Q(owner_user=user)
            | Q(owner_group__members=user)
            | Q(spheres__admins=user)
            | Q(location__members=user)
            | Q(host__members=user)
        ).distinct()


class EventManager(models.Manager):
    def get_queryset(self):
        return (
            EventQuerySet(self.model, using=self._db)
            .prefetch_related("times")
            .prefetch_related("images")
        )


class EventTimeQuerySet(models.QuerySet):
    def future(self, truncate_time_today=True):
        """
        Selects all events that start in the future or haven't yet finished
        """
        if truncate_time_today:
            now = utils.get_now().replace(minute=0, hour=0, second=0)
        else:
            now = utils.get_now()
        return self.filter(Q(start__gte=now) | Q(end__gte=now))

    def past(self, truncate_time_today=True):
        """
        Selects all irrelevant events, i.e. events that have ended
        """
        if truncate_time_today:
            now = utils.get_now().replace(minute=0, hour=0, second=0)
        else:
            now = utils.get_now()
        return self.filter(Q(start__lt=now) & (Q(end__lt=now) | Q(end=None)))

    def active(self, unlisted_except_owner=None):
        """Returns EventTime queryset of active events - meaning all events that should be PUBLIC"""
        if unlisted_except_owner:
            return self.filter(
                Q(event__unlisted=False)
                | Q(
                    Q(event__owner_user=unlisted_except_owner)
                    | Q(event__owner_group__members=unlisted_except_owner)
                ),
                event__published=True,
                event__deleted=False,
            )
        else:
            return self.filter(
                event__published=True, event__deleted=False, event__unlisted=False
            )


class EventTimeManager(models.Manager):
    def get_queryset(self):
        return EventTimeQuerySet(self.model, using=self._db)


class EventRecurrenceQuerySet(models.QuerySet):
    def future(self, truncate_time_today=True):
        """
        Selects all events that start in the future or haven't yet finished
        """
        if truncate_time_today:
            now = utils.get_now().replace(minute=0, hour=0, second=0)
        else:
            now = utils.get_now()
        return self.filter(Q(times__start__gte=now), Q(end__gt=now) | Q(end=None))

    def past(self, truncate_time_today=True):
        """
        Selects all irrelevant events, i.e. events that have ended
        """
        if truncate_time_today:
            now = utils.get_now().replace(minute=0, hour=0, second=0)
        else:
            now = utils.get_now()
        return self.filter(Q(times__start__lt=now), Q(end__lt=now) | Q(end=None))

    def active(self, unlisted_except_owner=None):
        """Returns EventTime queryset of active events"""
        if unlisted_except_owner:
            return self.filter(
                Q(event__unlisted=False)
                | Q(
                    Q(event__owner_user=unlisted_except_owner)
                    | Q(event__owner_group__members=unlisted_except_owner)
                ),
                event__published=True,
                event__deleted=False,
            )
        else:
            return self.filter(
                event__published=True, event__deleted=False, event__unlisted=False
            )


class EventRecurrenceManager(models.Manager):
    def get_queryset(self):
        return EventRecurrenceQuerySet(self.model, using=self._db)


class SphereQuerySet(models.QuerySet):
    def active(self):
        """Returns active spheres"""
        return self.filter(hidden=False)

    def display_in_menu(self):
        return self.filter(hidden_menu=False)


class TagProperty(models.Model):
    """
    Adds properties to a set of tags in order to display translation-aware
    information about the tags.

    This can be used to display a feature element for all objects with the specified
    tag.
    """

    sphere = models.ForeignKey("Sphere", on_delete=models.CASCADE)

    tags = TaggableManager()

    locale = models.CharField(
        max_length=8,
        choices=settings.LANGUAGES,
        verbose_name=_("Language"),
        help_text=_("Events tagged with this are featured in this language."),
    )

    feature_headline = models.CharField(null=True, blank=False, max_length=512)

    feature_image = models.ImageField(null=True, blank=True, upload_to="tags/")

    enabled = models.BooleanField(default=False)

    show_as_total_summary = models.BooleanField(default=False)

    def future_events(self):
        return Event.objects.future().filter(tags__in=self.tags.all())

    def __str__(self):
        return f"{self.feature_headline} ({self.locale})"

    class Meta:
        verbose_name = _("Tag property")
        verbose_name_plural = _("Tag properties")


class Sphere(models.Model):
    """
    Spheres are local versions of a site containing sets of events. Over time,
    they may change and define their own themes, priorities etc. We don't know.
    """

    name = models.CharField(max_length=255)

    slug = models.SlugField(
        null=True,
        blank=True,
        verbose_name=_("slug"),
        help_text=_(
            "The part of a URL that is displayed in /sphere/&lt;slug&gt;/"
        ),
    )

    default = models.BooleanField(default=False)
    hidden = models.BooleanField(
        default=False,
        verbose_name=_("hidden"),
        help_text=_("Hides the sphere so it cannot be selected"),
    )
    hidden_menu = models.BooleanField(
        default=False,
        verbose_name=_("hidden in menus"),
        help_text=_(
            "Sphere can be selected but isn't displayed in menu. This is useful for bootstrapping a new sphere."
        ),
    )

    admins = models.ManyToManyField(
        "users.User",
        limit_choices_to={"is_staff": True},
        blank=True,
    )

    sub_spheres = models.ManyToManyField(
        "self",
        verbose_name=_("Related spheres"),
        blank=True,
        help_text=_(
            "Other spheres intersecting or contained within this sphere. This can only have one level of 'nested' spheres - you can only choose spheres that aren't also containing other spheres."
        ),
        limit_choices_to={"sub_spheres": None},
        related_name="metaspheres",
        symmetrical=False,
    )

    priority = models.PositiveSmallIntegerField(
        verbose_name=_("Sorting weight (higher=first)"), default=1
    )

    MODERATION_OPEN = "00-open"
    MODERATION_SILENT = "50-silent"
    moderation = models.CharField(
        default=MODERATION_OPEN,
        choices=[
            (MODERATION_OPEN, _("Open (no moderation)")),
            (MODERATION_SILENT, _("Silent (lockdown against abuse)")),
        ],
        max_length=16,
    )

    def get_moderation(self):
        return self.moderation.split("-")[-1] if self.moderation else None

    class Meta:
        ordering = ("default", "-priority", "name")
        verbose_name = _("Sphere")
        verbose_name_plural = _("Spheres")

    def save(self, *args, **kwargs):
        sluggify_instance(self, Sphere, "name", "slug")
        # Change all other existing default=True instances to default=False
        if self.default:
            Sphere.objects.exclude(pk=self.pk).filter(default=True).update(
                default=False
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """
        Guard the default sphere, then actually delete.

        Upstream's version never called super().delete(), so `sphere.delete()`
        silently did nothing and returned None — the caller got no exception
        and no deletion. The guard is also restated to match its evident
        intent: something must remain default, so refuse to remove the default
        sphere while others exist. Deleting the last sphere is fine.
        """
        if self.default and Sphere.objects.exclude(pk=self.pk).exists():
            raise ProtectedError(
                "Cannot delete the default Sphere — make another one default first.",
                [self],
            )
        return super().delete(*args, **kwargs)

    objects = SphereQuerySet.as_manager()

    def __str__(self):
        return self.name

    @staticmethod
    def get_default():
        """
        This can be cached in-memory insofar that we don't do any more funky
        stuff with the Spheres, like related querysets etc.
        """
        try:
            return Sphere.objects.get(default=True)
        except Sphere.DoesNotExist:
            return Sphere.objects.create(
                name="Auto-created sphere",
                slug="auto",
                default=True,
                hidden=False,
            )

    @staticmethod
    def get_default_cached():
        """
        This can be cached in-memory insofar that we don't do any more funky
        stuff with the Spheres, like related querysets etc.
        """
        if getattr(Sphere, "_cached_default", None):
            return Sphere._cached_default
        else:
            Sphere._cached_default = Sphere.get_default()
            return Sphere._cached_default

    @staticmethod
    def get_all_cached():
        """
        This can be cached in-memory insofar that we don't do any more funky
        stuff with the Spheres, like related querysets etc.
        """
        spheres = cache.get("tollered_all_spheres", None)
        if not spheres:
            spheres = list(Sphere.objects.active().display_in_menu())
            cache.set("tollered_all_spheres", spheres)

        return spheres

    @staticmethod
    def get_by_id_or_default(sphere_id=None):
        """
        Fetches a sphere by its ID or returns the default sphere
        """
        if not sphere_id:
            return Sphere.get_default()
        try:
            return Sphere.objects.get(pk=sphere_id)
        except Sphere.DoesNotExist:
            return Sphere.get_default()

    @staticmethod
    @lru_cache(maxsize=128)
    def get_by_id_or_default_cached(sphere_id=None):
        """
        Fetches a sphere by its ID or returns the default sphere
        """
        return Sphere.get_by_id_or_default(sphere_id=sphere_id)


class Event(models.Model):
    """
    Recurrence:

    An event can be ascribed as many EventTime instances as necessary to express
    recurrence.

    Once in a while, we need to maintain this information, though. But we do not
    auto-create EventTime objects way into the future - there is no need for
    that.

    Calendars have "Edit this occurrence" or "Edit all occurrences"

    Likewise, we also need a way for events that have occurred to remain
    untouched, while future events can be edited.

    https://github.com/bmoeskau/Extensible/blob/master/recurrence-overview.md
    """

    _duplicate_fields = [
        "origin_sphere",
        "name",
        "short_description",
        "description",
        "slug",
        "host",
        "location",
        "unlisted",
        "online",
        "location_tba",
        "venue_name",
        "street",
        "city",
        "zip_code",
        "owner_user",
        "owner_group",
        "display_owner_user",
        "tags",
    ]

    def __init__(self, *args, **kwargs):
        """Save original values for later diff compare"""
        super().__init__(*args, **kwargs)
        self.original_values = {
            "published_on": self.published_on,
            "unlisted": self.unlisted,
        }

    spheres = models.ManyToManyField(
        Sphere,
        blank=True,
        verbose_name=_("spheres"),
        help_text=_(
            "These are the spheres in which the event should be relevant for. "
            "A sphere may have a meta-sphere, this does not need inclusion here."
        ),
    )

    origin_sphere = models.ForeignKey(
        Sphere,
        on_delete=models.PROTECT,
        verbose_name=_("origin sphere"),
        help_text=_(
            "Out of the set of spheres, the origin sphere is where the event is anchored "
            "which can be displayed to users. It also has significance since moderation "
            "is delegated to the moderators/admins of the origin sphere."
        ),
        related_name="origin_events",
    )

    name = models.CharField(
        max_length=255,
        verbose_name=_("name"),
    )
    short_description = models.TextField(
        blank=True,
        verbose_name=_("short description"),
        help_text=_(
            "A special short version of the event description, leave blank to auto-generate."
        ),
    )
    description = models.TextField(
        blank=True,
        verbose_name=_("description"),
        help_text=_("Enter details, which will be displayed on the event's own page."),
    )

    slug = models.SlugField(
        null=True,
        blank=True,
        verbose_name=_("slug"),
        help_text=_("The part of a URL that is displayed in /event/<slug>/"),
    )

    host = models.ForeignKey(
        "users.Group",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="events",
        help_text=_(
            "A group may host an event and be displayed as the author of the event text."
        ),
    )

    location = models.ForeignKey(
        "users.Location",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="events_here",
        help_text=_("The location (venue) of the event."),
    )

    featured = models.BooleanField(
        default=False, help_text=_("Force an event to be part of featured events.")
    )
    not_featured = models.BooleanField(
        default=False,
        help_text=_(
            "Suppress an event from automatically showing up in the featured events list."
        ),
    )
    published = models.BooleanField(default=True)
    deleted = models.BooleanField(default=False)
    unlisted = models.BooleanField(
        default=False,
        verbose_name=_("unlisted"),
        help_text=_(
            "Event does not show up anywhere on lists but may otherwise seem active."
        ),
    )

    online = models.BooleanField(
        default=False,
        verbose_name=_("Online event"),
        help_text=_("Use the Description field to tell users how to join or sign up."),
    )
    location_tba = models.BooleanField(default=False, verbose_name=_("TBA"))

    is_cancelled = models.BooleanField(default=False)

    # Festivals etc. have parent events
    parent_event = models.ForeignKey(
        "self",
        verbose_name=_("Parent event"),
        help_text=_(
            "Shows the event as part of another event (for instance a festival)"
        ),
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="child_events",
    )

    venue_name = models.CharField(
        max_length=255,
        verbose_name=_("venue name"),
        blank=True,
        null=True,
    )
    street = models.CharField(
        max_length=255,
        verbose_name=_("street"),
        blank=True,
        null=True,
    )
    city = models.CharField(
        max_length=255,
        verbose_name=_("city"),
        blank=True,
        null=True,
    )
    zip_code = models.CharField(
        verbose_name=_("zip code"),
        blank=True,
        null=True,
        max_length=16,
    )

    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)
    deleted_on = models.DateTimeField(null=True, blank=True, editable=False)
    published_on = models.DateTimeField(
        null=True,
        blank=True,
        help_text=_(
            "When an event got published, automatically filled first time that "
            "the event is published."
        ),
    )
    publish_reminders_sent = models.IntegerField(
        verbose_name=_("Publish reminders sent"),
        editable=False,
        null=True,
    )

    owner_user = models.ForeignKey(
        "users.User",
        verbose_name=_("owner (user)"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="owned_events",
    )
    # This will become a ManyToManyField
    owner_group = models.ForeignKey(
        "users.Group",
        verbose_name=_("owner (group)"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="owned_events",
    )

    display_owner_user = models.BooleanField(
        default=False,
        verbose_name=_("Displays username of owner"),
    )

    # TODO: This is not used, delete?
    edit_secret = models.CharField(
        max_length=255,
        verbose_name=_("edit secret"),
        blank=True,
        null=True,
        editable=False,
    )

    # TODO: This is not used, delete?
    view_secret = models.CharField(
        max_length=255,
        verbose_name=_("view secret"),
        blank=True,
        null=True,
        editable=False,
    )

    objects = EventManager.from_queryset(EventQuerySet)()
    tags = TaggableManager(blank=True)

    class Meta:
        verbose_name = _("Event")

    def save(self, *args, **kwargs):
        """
        Auto-populates the slug field if it isn't filled in.
        """
        sluggify_instance(self, Event, "name", "slug")
        if self.published and not self.published_on:
            self.published_on = timezone.now()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name

    @transaction.atomic
    def duplicate(self, duplicated_by=None) -> "Event":
        """
        Duplicate an event.

        New event is unpublished, pending manual adjustments:

        * Date needs to be adjusted (automatically using today's date)
        * Copies text, image, location, owner
        * Copies any recurrence rule
        """
        duplication = {
            field_name: getattr(self, field_name)
            for field_name in self._duplicate_fields
        }
        if duplicated_by:
            duplication["owner_user"] = duplicated_by
        new_event = Event.objects.create(published=False, **duplication)
        for sphere in self.spheres.all():
            new_event.spheres.add(sphere)

        # We only duplicate the first event_time. Most events have just one,
        # and if they have more than that, the duplication is almost certainly
        # unexpected.
        event_time = self.times.order_by("-is_cancelled", "pk").first()
        start = timezone.now()
        if event_time.end:
            end = (timezone.now() - event_time.start) + event_time.end
        else:
            end = None
        new_event_time = new_event.times.create(
            start=start,
            end=end,
            comment=event_time.comment,
            description=event_time.description,
        )

        # There is a recurrence to copy
        if event_time.recurrence:
            new_event_time.recurrence = event_time.recurrence.duplicate(
                new_event, new_event_time
            )
            # Sync the recurrence for the first time
            new_event_time.recurrence.sync()

        for image in self.images.all():
            image.duplicate(new_event)

        for link in self.links.all():
            link.duplicate(new_event)

        return new_event

    def get_is_parent_or_child(self):
        """This anticipates using prefetch_related on child_events"""
        return bool(self.parent_event_id) or self.child_events.all()

    def get_main_event(self):
        """This anticipates using prefetch_related on child_events"""
        return self.parent_event or (self if self.child_events.all() else None)

    def reset_moderation(self):
        moderation = settings.TOLLERED_GLOBAL_MODERATION
        max_moderation = self.spheres.all().order_by("-moderation").first()
        if max_moderation:
            moderation = max_moderation.get_moderation()

        if moderation == "silent" and not self.unlisted:
            self.unlisted = True
            # Notifications are sent through signals
            self.save()

    def share_link(self):
        current_site = Site.objects.get_current()
        domain = current_site.domain
        return "https://{}{}".format(
            domain, reverse("event_detail_short", kwargs={"pk": self.pk})
        )

    def get_display_host(self):
        if self.host:
            return self.host.name
        if self.owner_user and self.display_owner_user:
            return self.owner_user.get_display_name()
        return gettext("Unspecified host")

    def get_display_venue(self):
        if self.venue_name:
            return self.venue_name
        if self.location:
            return self.location.name
        if self.location_tba:
            return _("TBA (To Be Announced)")
        return gettext("Unspecified location")

    def get_short_description(self):
        """
        Fetches a short description of the event.
        """
        if not self.short_description:
            return truncatewords(self.description, 100)
        return self.short_description

    @property
    def venue(self):
        if self.host:
            return self.host.name
        elif self.venue_name:
            return self.venue_name
        return gettext("Unspecified")

    def can_edit(self, user):
        if not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        if self.owner_user == user:
            return True
        # Finally, we're gonna do a lookup on the related sphere's admins
        if self.spheres.filter(admins__pk=user.pk).exists():
            return True
        return False

    def get_absolute_url(self):
        if self.slug:
            return reverse(
                "calendar:event_detail", kwargs={"slug": self.slug, "pk": self.id}
            )
        return reverse("calendar:event_detail", kwargs={"pk": self.id})


class EventTime(models.Model):
    """
    Allows an event to take place at many different times
    """

    event = models.ForeignKey(Event, related_name="times", on_delete=models.CASCADE)
    start = models.DateTimeField(
        verbose_name=_("start"),
    )
    end = models.DateTimeField(
        verbose_name=_("end"),
        blank=True,
        null=True,
    )
    comment = models.CharField(
        max_length=255,
        verbose_name=_("comment"),
        help_text=_("Leave blank and nothing will be shown to readers"),
        blank=True,
        null=True,
    )
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)
    is_cancelled = models.BooleanField(default=False)

    recurrence = models.ForeignKey(
        "EventRecurrence",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name=_("recurrence"),
        help_text=_("Belonging to a recurring recurrence"),
        related_name="times",
    )
    #: This can be switched to False and if the EventTime belongs to an
    #: EventRecurrence, it will not be maintained automatically anymore.
    #: This allows for individual changes.
    recurrence_auto = models.BooleanField(
        default=False,
        verbose_name=_("automatic recurrence"),
        help_text=_(
            "If true, this recurrence is currently maintained automatically and "
            "has not been rescheduled. If the recurrence is edited, it may be "
            "changed automatically"
        ),
    )

    objects = EventTimeManager.from_queryset(EventTimeQuerySet)()

    #: An exception to the event's general description in case there are several EventTime instances for the same Event
    description = models.TextField(
        blank=True,
        verbose_name=_("description"),
        help_text=_(
            "Leave blank to use the general event's description. If filled in, will be displayed together when a user navigates to this specific occurrence of the event."
        ),
    )

    class Meta:
        verbose_name = _("Event time")
        ordering = ("start", "end")

    def __str__(self):
        representation = display_datetime(self.start)
        if self.end:
            if self.end.date() == self.start.date():
                representation += " - {}".format(display_time(self.end))
            else:
                representation += " - {}".format(display_datetime(self.end))
        return representation

    def get_absolute_url(self):
        return reverse(
            "calendar:event_detail",
            kwargs={"slug": self.event.slug, "pk": self.event.id, "time_pk": self.id},
        )


class EventUpdate(models.Model):
    """
    An update can be posted by event owners and will be visible on the event
    page for users to see.
    """

    event = models.ForeignKey(Event, related_name="updates", on_delete=models.CASCADE)

    description = models.TextField(
        blank=True,
        verbose_name=_("description"),
    )

    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Event update")
        ordering = ("created",)


class EventImage(models.Model):
    event = models.ForeignKey(Event, related_name="images", on_delete=models.CASCADE)
    image = models.ImageField(
        verbose_name=_("image"),
        help_text=_(
            "Allowed formats: JPEG, PNG, GIF. Please upload high resolution (>1000 pixels wide)."
        ),
        upload_to=image_upload_to,
    )
    priority = models.PositiveSmallIntegerField(
        default=0, help_text=_("0=first, 1=second etc.")
    )
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("priority",)

    def duplicate(self, event):
        new_file = ContentFile(self.image.read())
        new_file.name = self.image.name
        return EventImage.objects.create(
            event=event,
            image=new_file,
            priority=self.priority,
        )

    def thumb(self, width=100, height=75, crop="center", image_format=None):
        kwargs = {}
        if image_format:
            kwargs["format"] = image_format
        kwargs["crop"] = crop
        thumbnail = get_thumbnail(
            self.image, "{}x{}".format(width, height), quality=90, **kwargs
        )
        return thumbnail


class EventLink(models.Model):
    """
    Links have automatically generated labels, in this way we can
    potentially translate them or make them consistent. For instance,
    we can make Facebook links display with a warning.
    """

    event = models.ForeignKey(Event, related_name="links", on_delete=models.CASCADE)
    link = models.URLField(
        blank=False,
        null=False,
        max_length=2048,
        verbose_name=_("link"),
        help_text=_("Must begin with 'https://' or 'http://'"),
    )
    priority = models.PositiveSmallIntegerField(
        default=0, help_text=_("0=first, 1=second etc.")
    )
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("priority", "link")

    def duplicate(self, event):
        return EventLink.objects.create(
            event=event,
            link=self.link,
            priority=self.priority,
        )


class Recurrence(models.Model):
    """
    Inspired by RRULE for iCal format:

    https://www.kanzaki.com/docs/ical/rrule.html
    """

    #: List of types of recurrences that users can choose.
    RECURRENCE_TYPES = [
        ("every_week", _("Weekly")),
        ("biweekly_even", _("Even weeks")),
        ("biweekly_odd", _("Odd weeks")),
        ("first_week_of_month", _("First week of month")),
        ("second_week_of_month", _("Second week of month")),
        ("third_week_of_month", _("Third week of month")),
        ("last_week_of_month", _("Last week of month")),
    ]

    RECURRENCE_TYPES_WITH_WEEKDAY_NAME = [
        ("every_week", _("every {weekday}")),
        ("biweekly_even", _("{weekday}, even weeks")),
        ("biweekly_odd", _("{weekday}, odd weeks")),
        ("first_week_of_month", _("first {weekday} of month")),
        ("second_week_of_month", _("second {weekday} of month")),
        ("third_week_of_month", _("third {weekday} of month")),
        ("last_week_of_month", _("last {weekday} of month")),
    ]

    # Notice how these recurrences intersect. The really hard part occurs when
    # an recurrence changes it recurrence. You can't say if an existing "every_week"
    # recurrence is supposed to be the same as a new set of "last_week_of_month".
    every_week = models.BooleanField(default=False)
    biweekly_even = models.BooleanField(default=False)
    biweekly_odd = models.BooleanField(default=False)
    first_week_of_month = models.BooleanField(default=False)
    second_week_of_month = models.BooleanField(default=False)
    third_week_of_month = models.BooleanField(default=False)
    last_week_of_month = models.BooleanField(default=False)

    @classmethod
    def recurrence_type_static(cls, obj):
        if isinstance(obj, dict):
            # A dictionary
            for type_id, __ in cls.RECURRENCE_TYPES:
                if obj.get(type_id, False):
                    return type_id
        # A normal model instance w/ attributes
        for type_id, __ in cls.RECURRENCE_TYPES:
            if getattr(obj, type_id, False):
                return type_id

    @classmethod
    def recurrence_name_static(cls, obj, weekday_name=None):  # noqa: max-complexity=12
        """
        Returns a verbose representation of the recurrence, possibly using a
        label with the name of the weekday.
        """
        if weekday_name:
            if isinstance(obj, dict):
                # A dictionary
                for type_id, name in cls.RECURRENCE_TYPES_WITH_WEEKDAY_NAME:
                    if obj.get(type_id, False):
                        return name.format(weekday=weekday_name)
            # A normal model instance w/ attributes
            for type_id, name in cls.RECURRENCE_TYPES_WITH_WEEKDAY_NAME:
                if getattr(obj, type_id, False):
                    return name.format(weekday=weekday_name)

        # No weekday, just return the generic representation
        if isinstance(obj, dict):
            # A dictionary
            for type_id, name in cls.RECURRENCE_TYPES:
                if obj.get(type_id, False):
                    return name
        # A normal model instance w/ attributes
        for type_id, name in cls.RECURRENCE_TYPES:
            if getattr(obj, type_id, False):
                return name

    @property
    def recurrence_type(self):
        return self.recurrence_type_static(self)

    @property
    def recurrence_name(self):
        return self.recurrence_name_static(self)

    def _every_week_generator(self, start, end, duration):
        current_start = timedelta_fixed_time(start, days=7)
        while current_start < end:
            current_end = current_start + duration if duration else None
            yield current_start, current_end
            current_start = timedelta_fixed_time(current_start, days=7)

    def _biweekly_generator(self, start, end, duration, even_not_odd=True):
        current_start = start
        __, week, __ = current_start.date().isocalendar()

        # We account for a case where the anchor date is in fact NOT the same
        # even/odd week number of the recurrence.
        if week % 2 != (0 if even_not_odd else 1):
            current_start = timedelta_fixed_time(current_start, days=7)
        else:
            current_start = timedelta_fixed_time(current_start, days=14)
        while current_start < end:
            current_end = current_start + duration if duration else None
            yield current_start, current_end
            current_start = timedelta_fixed_time(current_start, days=14)

    def _monthly_generator(self, start, end, duration, offset_weeks=0):
        """
        :param: offset_weeks: The number of weeks from the beginning, 0=first week
        """
        current_start = start
        while True:
            if current_start.month == 12:
                first_day_in_month = current_start.replace(
                    year=current_start.year + 1,
                    month=1,
                    day=1,
                )
            else:
                first_day_in_month = current_start.replace(
                    month=current_start.month + 1,
                    day=1,
                )
            offset = (
                self.event_time_anchor.start.weekday() - first_day_in_month.weekday()
            )
            if offset < 0:
                offset += 7
            offset += 7 * offset_weeks
            current_start = first_day_in_month.replace(
                day=1 + offset,
            )
            current_end = current_start + duration if duration else None
            if current_start >= end:
                break
            yield current_start, current_end

    def _last_day_of_month_generator(self, start, end, duration):
        current_start = start
        target_weekday = current_start.weekday()
        while True:
            if current_start.month == 12:
                next_month = 1
                next_year = current_start.year + 1
            else:
                next_month = current_start.month + 1
                next_year = current_start.year
            # The weekday index is different in the "calendar" package so disregard
            __, last_day = calendar.monthrange(next_year, next_month)
            current_start = current_start.replace(
                year=next_year, month=next_month, day=last_day
            )
            last_day_weekday = current_start.weekday()
            diff = target_weekday - last_day_weekday
            if diff > 0:
                diff = -7 + diff
            current_start = current_start.replace(
                day=last_day + diff,
            )
            current_end = current_start + duration if duration else None
            if current_start >= end:
                break
            yield current_start, current_end

    class Meta:
        abstract = True


class EventRecurrence(Recurrence):
    #: A recurrence is based on an event and an anchored EventTime, which is then
    #: repeated in the recurrence. This means that we have the flexibility to
    #: have several recurrences for the same event.
    event = models.ForeignKey(
        Event, related_name="recurrences", on_delete=models.CASCADE
    )

    #: In order to duplicate an event, we need to start with the first time slot
    #: which is then duplicated. Afterwards, it might be edited separately, so
    #: this field is only useful for populating an EventRecurrence the first time.
    #: For weekly events, the anchor decides the weekday.
    event_time_anchor = models.ForeignKey(
        EventTime,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="recurrence_anchors",
    )

    #: The end time of a recurrence gives us an upper bound so recurrences aren't
    #: created for eternity. If none is supplied, we use a system-default
    #: relative to ``now()``. It should mean ``<``
    end = models.DateField(
        null=True,
        blank=True,
        verbose_name=_("End of recurrence"),
    )

    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    objects = EventRecurrenceManager.from_queryset(EventRecurrenceQuerySet)()

    def __str__(self):
        return (
            f"{self.event.name}: {self.recurrence_name} since {self.event_time_anchor}"
        )

    _duplicate_fields = [
        "end",
        "every_week",
        "biweekly_even",
        "biweekly_odd",
        "first_week_of_month",
        "second_week_of_month",
        "third_week_of_month",
        "last_week_of_month",
    ]

    def duplicate(self, event, event_time_anchor):
        if event == self.event:
            # This would hardly make sense, so let's just block it
            raise ValueError(
                "Duplication of recurrence wants a fresh event, not the same one"
            )
        if event_time_anchor == self.event_time_anchor:
            # Not trusting reusing the same event_time_anchor in a duplication
            raise ValueError(
                "Duplication of recurrence wants a fresh event_time_anchor, not the same one"
            )
        duplication = {
            field_name: getattr(self, field_name)
            for field_name in self._duplicate_fields
        }
        return EventRecurrence.objects.create(
            event=event,
            event_time_anchor=event_time_anchor,
            **duplication,
        )

    @property
    def recurrence_name(self):
        if self.event_time_anchor:
            weekday_name = date_format(self.event_time_anchor.start, "l")
        else:
            weekday_name = "no weekdays"
        return self.recurrence_name_static(self, weekday_name=weekday_name)

    @method_decorator(transaction.atomic)
    def sync(self, maximum=180, create_old_times=False):
        """
        This is in a transaction.

        Stupid examples of things that are annoying:

        - Editing the weekday of a recurrence, what to do with existing EventTimes!?
        - Editing the recurrence frequency

        Creates the necessary EventTime objects for an Event.
        That is to say: Given a "main" or "prototype" event, populate a recurrence
        of copied EventTime for some maximum, respecting

        :param create_old_times: Specifies that we should also create EventTime objects in the past.
        """
        now = utils.get_now()
        start = None
        existing_times_to_update_or_delete_from = None
        include_start_date = False
        if create_old_times:
            start = self.event_time_anchor.start
            existing_times_to_update_or_delete_from = start
        elif self.event_time_anchor.start >= now:
            start = self.event_time_anchor.start
            existing_times_to_update_or_delete_from = now
        else:
            # Fast-forward to the first occurrence in the future
            lookahead = timedelta_fixed_time(now, days=39)
            # We now know that the start date isn't the same as the anchor date and
            # that we're going to calculate the first start date.
            include_start_date = True
            existing_times_to_update_or_delete_from = now
            for pivot, __ in self.datetime_recurrence_generator(
                self.event_time_anchor.start, lookahead, None
            ):
                if pivot >= now:
                    start = pivot
                    break

            # It's possible that nothing is found
            if not start:
                raise RuntimeError(
                    "EventRecurrence.sync called with anchor in the past and not able to generate a future start date "
                    "from where the syncing should begin.\n\n"
                    f"Current anchor start: {self.event_time_anchor.start}\n"
                    f"Recurrence: {self.__str__()}"
                )

        existing_times = {
            et.start.date(): et
            for et in self.times.filter(
                recurrence_auto=True,
                start__date__gte=existing_times_to_update_or_delete_from.date(),
            )
        }
        updated_times = []
        for event_time in self.event_time_generator(
            start, maximum, existing_times, include_start_date=include_start_date
        ):
            event_time.save()
            updated_times.append(event_time)

        # Delete everything that existed before but is not part of this generated recurrence
        for et in existing_times.values():
            if et not in updated_times:
                # print(f"Deleting {et}")
                et.delete()

    def event_time_generator(self, start, maximum, existing_times, include_start_date):
        """A generator that yields new EventTime objects (unsaved)"""
        assert self.event_time_anchor, "Needs event_time_anchor (the first occurrence)"

        # Yield the anchor EventTime object through the update_or_add_to_recurrence
        # method, thus ensuring its validity for this recurrence.
        if start.date() <= self.event_time_anchor.start.date():
            yield self.update_or_add_to_recurrence(
                existing_times,
                event_time=self.event_time_anchor,
                is_auto_created=False,
            )

        # The end of the recurrence, either as given by an explicit user-defined
        # end datetime or as a number of days relative to the start of the
        # recurrence.
        system_wide_maximum = timedelta_fixed_time(start, days=maximum).date()
        end = self.end or system_wide_maximum

        end = timezone.make_aware(
            datetime.combine(min(end, system_wide_maximum), datetime.min.time())
        )

        # We store the duration of the anchor event in order to create dynamic
        # end times of each EventTime in the recurrence.
        if self.event_time_anchor.end:
            duration = self.event_time_anchor.end - self.event_time_anchor.start
        else:
            duration = None

        if include_start_date:
            if duration:
                event_time_end = start + duration
                # Edge-case: If the start and end are in DST and none-DST respectively
                # This might be the right or the wrong fix, depending on how people perceive
                # the DST change....
                if start.dst() and not end.dst():
                    duration += timedelta(hours=1)
                if not start.dst() and end.dst():
                    duration += timedelta(hours=-1)
            yield self.update_or_add_to_recurrence(
                existing_times, start, event_time_end
            )

        for event_time_start, event_time_end in self.datetime_recurrence_generator(
            start, end, duration
        ):
            yield self.update_or_add_to_recurrence(
                existing_times, event_time_start, event_time_end
            )

    def datetime_recurrence_generator(  # noqa: max-complexity=13
        self, start, end, duration
    ):
        """Generates start and end datetime objects"""

        if self.every_week:
            for event_time_start, event_time_end in self._every_week_generator(
                start, end, duration
            ):
                yield event_time_start, event_time_end

        else:
            if self.biweekly_even or self.biweekly_odd:
                for event_time_start, event_time_end in self._biweekly_generator(
                    start, end, duration, even_not_odd=self.biweekly_even
                ):
                    yield event_time_start, event_time_end

            if self.first_week_of_month:
                for event_time_start, event_time_end in self._monthly_generator(
                    start, end, duration, offset_weeks=0
                ):
                    yield event_time_start, event_time_end
            if self.second_week_of_month:
                for event_time_start, event_time_end in self._monthly_generator(
                    start, end, duration, offset_weeks=1
                ):
                    yield event_time_start, event_time_end
            if self.third_week_of_month:
                for event_time_start, event_time_end in self._monthly_generator(
                    start, end, duration, offset_weeks=2
                ):
                    yield event_time_start, event_time_end
            if self.last_week_of_month:
                for (
                    event_time_start,
                    event_time_end,
                ) in self._last_day_of_month_generator(start, end, duration):
                    yield event_time_start, event_time_end

    def update_or_add_to_recurrence(
        self,
        existing_times,
        event_time_start=None,
        event_time_end=None,
        event_time=None,
        is_auto_created=True,
    ):
        """
        Updates an existing event_time in recurrence, but if none exists, we
        create a new object.
        """
        assert event_time_start or event_time
        if event_time_start:
            if event_time_start.date() in existing_times:
                event_time = existing_times[event_time_start.date()]
            else:
                event_time = EventTime(event=self.event)
                event_time.start = event_time_start
                event_time.end = event_time_end
        event_time.recurrence = self
        event_time.recurrence_auto = is_auto_created
        return event_time


class Weekday(models.Model):
    name = models.CharField(
        max_length=255,
        verbose_name=_("name"),
    )
    number = models.PositiveSmallIntegerField(default=0, unique=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ("number",)


class OpeningHours(Recurrence):
    """
    A Location can have regular opening hours which we will display in a
    specific way, but not intended for normal calendar views and feeds.

    We do not support completely arbitrary opening hours, they are all based on
    a specific week day.

    With time, we can expand this to contain start and end dates, and individual
    exceptions (closing dates and closing hours).
    """

    weekday = models.ForeignKey(Weekday, on_delete=models.PROTECT)
    location = models.ForeignKey(
        "users.Location",
        on_delete=models.CASCADE,
        related_name="opening_hours",
    )
    opens = models.TimeField()
    closes = models.TimeField()

    class Meta:
        ordering = ("weekday__number", "opens")


class EventNotification(models.Model):
    notification = models.OneToOneField(
        "django_nyt.Notification",
        on_delete=models.CASCADE,
        related_name="event_notification",
    )
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="event_notifications",
    )


class OldEventSync(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    old_fk = models.PositiveIntegerField()
    is_series = models.BooleanField()

    class Meta:
        unique_together = ("old_fk", "is_series")
