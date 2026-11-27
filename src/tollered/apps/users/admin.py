from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import ReadOnlyPasswordHashField
from django.core.cache import cache
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone
from django.utils.translation import gettext as _

from tollered.apps.calendar.models import OpeningHours
from tollered.apps.calendar.models import Recurrence

from . import models


class OpeningHoursInline(admin.TabularInline):
    model = OpeningHours
    fields = ["weekday", "opens", "closes"] + [
        x[0] for x in Recurrence.RECURRENCE_TYPES
    ]


@admin.register(models.Group)
class GroupAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "group_type",
        "event_count",
        "deactivated",
        "is_restricted",
    )
    list_filter = (
        "is_restricted",
        "deactivated",
    )
    search_fields = ("name",)

    actions = ["set_deactivated", "set_activated"]

    @admin.action(description="Deactivate selected groups")
    def set_deactivated(self, request, queryset):
        result = queryset.update(deactivated=True)
        messages.success(
            request, _("{result} groups deactivated").format(result=result)
        )

    @admin.action(description="Activate selected groups")
    def set_activated(self, request, queryset):
        result = queryset.update(deactivated=False)
        messages.success(request, _("{result} groups activated").format(result=result))

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        now = timezone.now()
        qs = qs.annotate(
            # A Location is a Group with a child row, so both kinds appear
            # in this changelist. Label them rather than hide the locations:
            # EventAdmin autocompletes "host" and "owner_group" through this
            # queryset, and a location is allowed to host events.
            #
            # TODO: still reads as odd to the client -- Nils R-D, 2026-11-20:
            # "det är märkligt att 'platser' havner under 'grupper' når man har
            # oprettet et nyt sted". So the Typ column (group_type below) made
            # this changelist readable without making it obvious, and #6 is not
            # really closed. Note the front end does split the two properly, in
            # calendar/group/dashboard.html via GroupQuerySet.groups_only() and
            # .locations() -- worth checking which of the two surfaces he meant
            # before changing anything here.
            is_location=Exists(models.Location.objects.filter(pk=OuterRef("pk"))),
            active_hosts=Count(
                "events",
                filter=Q(events__published=True)
                & (Q(events__times__start__gte=now) | Q(events__times__end__gte=now)),
                distinct=True,
            ),
            active_locations=Count(
                "location__events_here",
                filter=Q(location__events_here__published=True)
                & (
                    Q(location__events_here__times__start__gte=now)
                    | Q(location__events_here__times__end__gte=now)
                ),
                distinct=True,
            ),
            group_owned_events=Count(
                "owned_events",
                filter=Q(owned_events__published=True)
                & (
                    Q(owned_events__times__start__gte=now)
                    | Q(owned_events__times__end__gte=now)
                ),
                distinct=True,
            ),
        )

        return qs

    @admin.display(description="Upcoming published events")
    def event_count(self, instance):
        return (
            instance.active_hosts
            + instance.active_locations
            + instance.group_owned_events
        )

    @admin.display(description=_("Type"), ordering="is_location")
    def group_type(self, instance):
        return _("Location") if instance.is_location else _("Group")


@admin.register(models.Location)
class LocationAdmin(admin.ModelAdmin):
    actions = ["remove_address"]

    @admin.action(description=_("Remove address details and hide (privacy request)"))
    def remove_address(self, request, queryset):
        """
        Take a place off the calendar because its address should not be here.

        The case: someone puts on an event at their own house, ticks "save
        this place", and later wants the address gone. Deleting the event
        does not do it -- the place keeps a public page of its own at
        /location/<pk>/ and stays in the Places list, and the event carries
        its own denormalised copy of the address besides.

        So this does all three parts at once: clears the address off the
        place, clears it off every event pointing at the place, and hides
        the place. Hidden rather than deleted -- deleting a Location takes
        the Group row underneath it with it, including anyone who was a
        member, and that is not what was asked for.

        What it cannot undo: anyone subscribed to the iCal feed already has
        a copy in their own calendar, and a search engine may have the old
        page cached. Say so rather than imply the address is now unfindable.
        """
        from tollered.apps.calendar.admin import scrub_event_address

        places = 0
        events = 0
        for place in queryset:
            for event in list(place.events_here.all()):
                scrub_event_address(event)
                events += 1
            place.street = None
            place.zip_code = None
            place.city = None
            place.deactivated = True
            place.save(update_fields=["street", "zip_code", "city", "deactivated"])
            places += 1

        # Feeds are cache_page'd for 15 minutes and the front page caches a
        # fragment; without this the address is still served after removal.
        cache.clear()
        messages.success(
            request,
            _(
                "Address removed from %(places)s place(s) and %(events)s event(s), "
                "and the place(s) hidden. Note that iCal subscribers already hold "
                "a copy, and a search engine may still have the old page cached."
            )
            % {"places": places, "events": events},
        )

    list_display = ("name", "event_count", "deactivated", "is_restricted")
    list_filter = (
        "is_restricted",
        "deactivated",
    )
    search_fields = ("name",)
    inlines = [OpeningHoursInline]

    actions = ["set_deactivated", "set_activated"]

    @admin.action(description="Deactivate selected locations")
    def set_deactivated(self, request, queryset):
        result = queryset.update(deactivated=True)
        messages.success(
            request, _("{result} locations deactivated").format(result=result)
        )

    @admin.action(description="Activate selected groups")
    def set_activated(self, request, queryset):
        result = queryset.update(deactivated=False)
        messages.success(
            request, _("{result} locations activated").format(result=result)
        )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        now = timezone.now()
        qs = qs.annotate(
            active_locations=Count(
                "events_here",
                filter=Q(events_here__published=True)
                & (
                    Q(events_here__times__start__gte=now)
                    | Q(events_here__times__end__gte=now)
                ),
                distinct=True,
            ),
        )

        return qs

    @admin.display(description="Upcoming published events")
    def event_count(self, instance):
        return instance.active_locations


class UserApiTokenInline(admin.TabularInline):
    model = models.UserApiToken
    readonly_fields = ["api_token"]


class UserChangeForm(forms.ModelForm):
    """
    Change form for the admin, with the password shown as a hash.

    The field matters more than it looks. This admin used to be a plain
    ModelAdmin, which renders User.password as an ordinary CharField: whatever
    an admin typed into it was written to the column verbatim, unhashed. That
    is a cleartext password in the database, and it also would not work --
    check_password() hashes the input before comparing, so the account it was
    "set" on could no longer log in.

    ReadOnlyPasswordHashField displays the stored hash and never writes to it;
    setting a password goes through the admin's own change-password form,
    which calls set_password().
    """

    password = ReadOnlyPasswordHashField(
        label=_("Password"),
        help_text=_(
            "Passwords are not stored in readable form, so there is nothing to "
            "see here. Use the change-password form to set a new one. Note that "
            "signing in to the calendar normally needs no password at all -- it "
            "sends a one-time code by email."
        ),
    )

    class Meta:
        model = models.User
        fields = "__all__"


class UserCreationForm(forms.ModelForm):
    """
    Add form. Deliberately asks for no password.

    Accounts here sign in with a one-time emailed code, so a new user needs no
    password and gets an unusable one, exactly as the public signup flow does
    via UserManager.create_user().
    """

    class Meta:
        model = models.User
        fields = ("email", "nick")

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = user.email.lower()
        user.set_unusable_password()
        if commit:
            user.save()
        return user


@admin.register(models.User)
class UserAdmin(DjangoUserAdmin):
    """
    Built on django.contrib.auth's UserAdmin rather than a plain ModelAdmin,
    for the password handling above. Its fieldsets are respelled here because
    the stock ones name username/first_name/last_name/date_joined, and this
    User model has none of those -- it is email-first.
    """

    form = UserChangeForm
    add_form = UserCreationForm

    search_fields = ("email", "nick")
    ordering = ("email",)
    list_display = ("get_display_name", "email", "is_staff", "is_superuser")
    list_filter = ("is_staff", "is_superuser", "is_active")
    filter_horizontal = ("groups", "user_permissions")
    inlines = [UserApiTokenInline]

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (_("Profile"), {"fields": ("nick", "bio", "language_code")}),
        (
            _("Permissions"),
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                ),
                "description": _(
                    "Tick both <em>staff status</em> and <em>superuser status</em> "
                    "to give someone full access to this admin, including the "
                    "ability to promote others."
                ),
            },
        ),
        (_("Dates"), {"fields": ("last_login",)}),
    )
    readonly_fields = ("last_login",)

    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("email", "nick")}),
    )
