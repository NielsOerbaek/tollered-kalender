from datetime import timedelta

from django import forms
from django.db.models import Q
from django.forms.models import BaseInlineFormSet
from django.forms.models import inlineformset_factory
from django.utils import timezone
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from tollered.apps.calendar import widgets
from tollered.apps.calendar.utils import get_now
from tollered.apps.calendar.widgets import ImageInput
from tollered.apps.users.models import Group
from tollered.apps.users.models import Location

from taggit.models import Tag

from . import models
from .templatetags import tollered_tags


def _find_by_name(queryset, typed):
    """
    First row in ``queryset`` whose name matches ``typed``, ignoring case and
    surrounding whitespace.

    Folded in Python rather than with __iexact, which does not do what it
    looks like here. SQLite's case-insensitive comparison is ASCII-only
    unless built with ICU, so "BYGDEGÅRDEN" does not match "Bygdegården" and
    "Nääs" matches nothing but itself -- which would have let through exactly
    the duplicates this is meant to stop, in a Swedish village where most
    names carry å, ä or ö. str.casefold() folds the whole alphabet.

    Iterating is fine at this size: one sphere, a dozen groups and a handful
    of venues, and only on the path where someone is typing a new name.
    """
    needle = (typed or "").strip().casefold()
    if not needle:
        return None
    for row in queryset:
        if (row.name or "").strip().casefold() == needle:
            return row
    return None


class EventForm(forms.ModelForm):
    (LOCATION_EXISTING, LOCATION_NEW, LOCATION_TBA, LOCATION_ONLINE_ONLY) = range(4)
    # Upstream defined these on CreateEventForm only, so an event's group could
    # be set when it was created and never changed afterwards. They live here
    # now; event_form.html already guards on `{% if form.host_choice %}`, so
    # the block simply appears on the update page too.
    HOST_USER, HOST_EXISTING, HOST_NEW, HOST_NONE = range(4)

    def __init__(self, *args, **kwargs):  # noqa: max-complexity=13
        self.user = kwargs.pop("user", None)
        initial = kwargs.get("initial", {})
        instance = kwargs.get("instance", None)
        if instance and instance.pk:
            if instance.location:
                initial["location_choice"] = self.LOCATION_EXISTING
            elif instance.location_tba:
                initial["location_choice"] = self.LOCATION_TBA
            elif instance.venue_name:
                initial["location_choice"] = self.LOCATION_NEW
            elif instance.online:
                initial["location_choice"] = self.LOCATION_ONLINE_ONLY
            else:
                initial["location_choice"] = self.LOCATION_EXISTING

            if instance.recurrences.exists():
                initial["recurrence_choice"] = True

        if instance and instance.pk:
            initial["spheres"] = instance.spheres.all().values_list("id", flat=True)

        kwargs["initial"] = initial
        super().__init__(*args, **kwargs)

        # Categories. Upstream drove this field from TagProperty ("featured
        # tags"), a curation mechanism this instance does not use — with no
        # TagProperty rows the field rendered empty, so an event created
        # through the UI could never be given a category and therefore never
        # appeared under any of the front page's filter chips.
        #
        # The choices are the configured TOLLERED_CATEGORIES instead. Values
        # are tag *names*, because taggit's .set() matches on name; passing
        # slugs would silently create a second tag with a suffixed slug.
        if self.user:
            if self.user.is_superuser:
                self.fields["host"].queryset = Group.objects.filter(
                    deactivated=False, location=None
                )
            else:
                self.fields["host"].queryset = Group.objects.filter(
                    members=self.user, deactivated=False
                )

        # Preselect the radio that matches how the event is already hosted, so
        # opening the update page does not silently default to "no group".
        if self.instance and self.instance.pk and "host_choice" not in self.initial:
            if self.instance.host_id:
                self.initial["host_choice"] = self.HOST_EXISTING
                self.initial["host"] = self.instance.host_id
            elif self.instance.display_owner_user:
                self.initial["host_choice"] = self.HOST_USER
            else:
                self.initial["host_choice"] = self.HOST_NONE

        category_slugs = [slug for slug, _name in tollered_tags.get_categories()]
        by_slug = {t.slug: t for t in Tag.objects.filter(slug__in=category_slugs)}
        tags = [by_slug[slug] for slug in category_slugs if slug in by_slug]
        self.fields["tags"].choices = [(t.name, t.name) for t in tags]
        if self.instance and self.instance.pk:
            # Ensure that previously chosen tags are not removed if somehow the featured tag isnt available
            # anymore.
            previous_tags = self.instance.tags.all()
            self.fields["tags"].initial = []
            for tag in previous_tags:
                # A tag that is no longer a configured category still has to be
                # offered, or saving the form would quietly strip it.
                if tag not in tags:
                    self.fields["tags"].choices.append((tag.name, tag.name))
                self.fields["tags"].initial.append(tag.name)

            # Always allow previously used parent event, so we don't truncate the value in subsequent updates
            if instance.parent_event:
                self.fields["parent_event"].queryset = (
                    models.Event.objects.editable_by_user(self.user).future()
                    | models.Event.objects.filter(id=instance.parent_event.id)
                )
            else:
                self.fields[
                    "parent_event"
                ].queryset = models.Event.objects.editable_by_user(self.user).future()
        else:
            # Allow to select parent events in the future that the user has access to edit.
            # This means a user cannot add their event to some other user's event.
            self.fields[
                "parent_event"
            ].queryset = models.Event.objects.editable_by_user(self.user).future()

        # Upstream django-dukop federates several city calendars ("spheres"), so it
        # asks which one an event belongs to. Tollered runs a single sphere,
        # where that question has exactly one possible answer and only serves
        # to confuse. Keep the fields — the save path and signals rely on
        # origin_sphere — but hide them and answer on the user's behalf.
        # The flag drives event_form.html; this restores itself automatically
        # if a second sphere is ever added.
        sphere_choices = models.Sphere.objects.active().filter(sub_spheres=None)
        self.single_sphere = sphere_choices.count() < 2
        if self.single_sphere:
            only_sphere = sphere_choices.first()
            if only_sphere:
                self.fields["origin_sphere"].widget = forms.HiddenInput()
                self.fields["origin_sphere"].initial = only_sphere.pk
                self.fields["origin_sphere"].help_text = ""
                self.fields["spheres"].widget = forms.MultipleHiddenInput()
                self.fields["spheres"].initial = [only_sphere.pk]
                self.fields["spheres"].help_text = ""

    origin_sphere = forms.ModelChoiceField(
        widget=forms.RadioSelect(),
        queryset=models.Sphere.objects.active().filter(sub_spheres=None),
        label=_("Calendar"),
        required=True,
        help_text=_(
            "Select the primary calendar for which this event is relevant. If other calendars apply, you can choose them under 'Listing options'",
        ),
    )

    spheres = forms.ModelMultipleChoiceField(
        widget=forms.CheckboxSelectMultiple,
        queryset=models.Sphere.objects.active().filter(sub_spheres=None),
        label=_("Calendars"),
        help_text=_("Select other calendars which this event is relevant for."),
        required=False,
    )

    location = forms.ModelChoiceField(
        queryset=Location.objects.filter(
            deactivated=False, is_restricted=False
        ).distinct(),
        required=False,
        label=_("Location"),
        help_text=_(
            "Choose an existing location and add this event to the location's list of events"
        ),
    )

    location_choice = forms.TypedChoiceField(
        choices=[
            (LOCATION_EXISTING, "existing"),
            (LOCATION_NEW, "new"),
            (LOCATION_TBA, "tba"),
            (LOCATION_ONLINE_ONLY, "online"),
        ],
        coerce=lambda val: int(val),
        widget=forms.RadioSelect(),
        required=True,
    )

    location_new = forms.BooleanField(
        label=_("Save location"),
        help_text=_(
            "Add the location as a fixed location for other users and groups to choose from when making events. "
            "Add only if the location will host/have future reoccurring events. Please consider relevance and check "
            "above Existing Location for potential duplicates."
        ),
        required=False,
    )

    recurrence_choice = forms.BooleanField(
        widget=forms.RadioSelect(),
        required=False,
        initial=False,
    )

    host_choice = forms.TypedChoiceField(
        choices=[
            (HOST_USER, "user"),
            (HOST_EXISTING, "existing"),
            (HOST_NEW, "new"),
            (HOST_NONE, "unspecified"),
        ],
        coerce=lambda val: int(val),
        widget=forms.RadioSelect(),
        required=False,
    )

    host = forms.ModelChoiceField(
        queryset=Group.objects.none(),
        required=False,
        label=_("Host group"),
        help_text=_("Choose one of your existing groups or create a new one"),
    )

    new_host = forms.CharField(
        label=_("New group"),
        help_text=_(
            "Name of the new group, for instance 'Marxist Book Reading Circle'"
        ),
        required=False,
    )

    tags = forms.TypedMultipleChoiceField(
        choices=[],
        required=False,
        label="Kategori",
        help_text="Välj det som passar bäst. Kategorin styr färgen på etiketten och filtren på förstasidan.",
        coerce=lambda val: str(val),
        widget=forms.CheckboxSelectMultiple(),
    )

    parent_event = forms.ModelChoiceField(
        queryset=models.Event.objects.none(),
        label=_("Main event"),
        help_text=_(
            "This event is part of the chosen event and should be listed in its program."
        ),
        required=False,
    )

    def clean(self):
        cleaned_data = super().clean()
        venue_name = self.cleaned_data.get("venue_name", None)
        location_choice = self.cleaned_data.get("location_choice", None)
        if location_choice == self.LOCATION_NEW and not venue_name:
            self.add_error("venue_name", _("You should supply a name of the location"))

        # Both "new group" and "new location" were free text that went straight
        # to objects.create(), so "Tollereds byalag" and "Tollereds Byalag"
        # became two groups with the same members' events split between them.
        # That had already happened in production once.
        #
        # Matching is case-insensitive and whitespace-trimmed, which is how a
        # person reads a name. Deactivated rows are excluded: an admin hid
        # those on purpose and reviving one by name-collision would undo that.
        new_host = (self.cleaned_data.get("new_host") or "").strip()
        host_choice = self.cleaned_data.get("host_choice", None)
        if host_choice == self.HOST_NEW and new_host:
            clash = _find_by_name(
                Group.objects.filter(deactivated=False).groups_only(), new_host
            )
            # A member may reuse their own group -- that is just a duplicate
            # avoided, and save() does it. Anyone else must not: the "existing
            # group" dropdown is deliberately limited to groups you belong to,
            # so letting a non-member attach an event to a group by typing its
            # name would be a way around that.
            if (
                clash
                and self.user
                and not self.user.is_superuser
                and not clash.members.filter(pk=self.user.pk).exists()
            ):
                self.add_error(
                    "new_host",
                    _(
                        "There is already a group called \u201c%(name)s\u201d. If that is "
                        "your group, ask someone in it to invite you, and it will "
                        "show up in the list above. Otherwise, pick another name."
                    )
                    % {"name": clash.name},
                )
        return cleaned_data

    class Meta:
        model = models.Event
        fields = (
            "name",
            "description",
            "is_cancelled",
            "online",
            "location",
            "venue_name",
            "street",
            "zip_code",
            "city",
            "origin_sphere",
            "spheres",
            "location_choice",
            "parent_event",
            "host",
            "new_host",
            "host_choice",
        )
        help_texts = {
            "host": _(
                "A group may host an event and be displayed as the author of the event text. You can only choose an existing group if you have been allowed membership of that group."
            )
        }

    def save(self, commit=True):
        """
        The implementation of commit is a bit false: We know that this can be
        called with commit=False from inheriting classes, but we will still
        create new locations. To change this behavior, wrap calls in
        transaction.atomic
        """

        cleaned_data = self.cleaned_data
        instance = super().save(commit=False)
        location_choice = cleaned_data["location_choice"]

        # This should be overwritten explicitly
        instance.location_tba = False

        if location_choice == self.LOCATION_EXISTING and instance.location:
            instance.venue_name = instance.location.name
            instance.street = instance.location.street
            instance.zip_code = instance.location.zip_code
            instance.city = instance.location.city

        elif location_choice == self.LOCATION_NEW:
            if cleaned_data["location_new"]:
                # Reuse a venue of the same name rather than add a second row
                # for it -- venues are shared, and the "existing location"
                # dropdown already offers every non-restricted one to
                # everybody, so this grants nothing new.
                #
                # No members.add() on the reuse path: whoever created the
                # venue keeps it. Being added here would hand edit rights over
                # someone else's venue to anyone who retypes its name.
                existing = _find_by_name(
                    Location.objects.filter(deactivated=False, is_restricted=False),
                    instance.venue_name,
                )
                if existing:
                    instance.location = existing
                else:
                    location = Location.objects.create(
                        name=instance.venue_name,
                        street=instance.street,
                        zip_code=instance.zip_code,
                        city=instance.city,
                    )
                    location.members.add(self.user)
                    instance.location = location

        elif location_choice == self.LOCATION_TBA:
            instance.location = None
            instance.venue_name = None
            instance.street = None
            instance.zip_code = None
            instance.city = None
            instance.location_tba = True

        elif location_choice == self.LOCATION_ONLINE_ONLY:
            instance.location = None
            instance.venue_name = None
            instance.street = None
            instance.zip_code = None
            instance.city = None
            instance.online = True

        host_choice = cleaned_data.get("host_choice")
        if host_choice == self.HOST_USER:
            instance.display_owner_user = True
            instance.host = None
        elif host_choice == self.HOST_NEW and cleaned_data.get("new_host"):
            # clean() has already rejected a name belonging to a group this
            # user is not in, so anything found here is their own group.
            name = cleaned_data["new_host"].strip()
            host = _find_by_name(
                Group.objects.filter(deactivated=False).groups_only(), name
            )
            if host is None:
                host = Group.objects.create(name=name)
                if self.user:
                    host.members.add(self.user)
            instance.host = host
            instance.display_owner_user = False
        elif host_choice == self.HOST_EXISTING:
            instance.display_owner_user = False
        elif host_choice == self.HOST_NONE:
            instance.host = None
            instance.display_owner_user = False

        if commit:
            instance.save()
            instance.tags.set(self.cleaned_data["tags"], clear=True)

        return instance


class CreateEventForm(EventForm):
    class Meta(EventForm.Meta):
        fields = (
            "name",
            "description",
            "online",
            "host",
            "new_host",
            "location",
            "venue_name",
            "street",
            "zip_code",
            "city",
            "origin_sphere",
            "spheres",
            "location_choice",
            "host_choice",
        )
        help_texts = {
            "host": _(
                "A group may host an event and be displayed as the author of the event text. You can only choose an existing group if you have been allowed membership of that group."
            )
        }

    def save(self, commit=True):
        # Host handling now lives on EventForm; the only thing special about
        # creation is that a new event starts unpublished.
        instance = super().save(commit=False)
        instance.published = False
        if commit:
            instance.save()
            instance.tags.set(self.cleaned_data["tags"], clear=True)
        return instance


class EventCancelForm(forms.ModelForm):
    class Meta:
        model = models.Event
        fields = ("is_cancelled",)


class EventPublishForm(forms.ModelForm):
    change_published = forms.CharField(required=False)
    change_unpublished = forms.CharField(required=False)

    def save(self, commit=True):
        event = super().save(commit=False)
        if self.cleaned_data["change_published"]:
            event.published = True
        elif self.cleaned_data["change_unpublished"]:
            event.published = False
        event.save()
        return event

    class Meta:
        model = models.Event
        fields = ("published",)


class EventDeleteForm(forms.ModelForm):
    def save(self, commit=True):
        event = super().save(commit=False)
        event.deleted_on = timezone.now()
        event.save()
        return event

    class Meta:
        model = models.Event
        fields = ("deleted",)
        help_texts = {"deleted": _("Confirm to permanently remove this event")}


class EventDuplicateForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        self.duplicated_by = kwargs.pop("duplicated_by", None)
        super().__init__(*args, **kwargs)

    def save(self, commit=True):
        event = super().save(commit=False)
        return event.duplicate(duplicated_by=self.duplicated_by)

    class Meta:
        model = models.Event
        fields = []


class EventTimeForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        initial = kwargs.get("initial", {})
        # default_start = (timezone.now() + timedelta(days=1)).replace(
        #     hour=12, minute=0, second=0
        # )
        # initial.setdefault("start", default_start)
        kwargs["initial"] = initial
        super().__init__(*args, **kwargs)

    # Declared form fields take their label from the attribute name, not from
    # the model's verbose_name, so the catalogue never sees them — hence the
    # explicit Swedish here.
    start = forms.SplitDateTimeField(
        widget=widgets.SplitDateTimeWidget(), label="Börjar"
    )
    end = forms.SplitDateTimeField(
        widget=widgets.SplitDateTimeWidget(),
        required=False,
        label="Slutar",
        help_text="Lämna tomt om du inte vet när det slutar.",
    )

    def clean_start(self):
        start = self.cleaned_data.get("start")
        # Existing objects can be edited to happen in the past
        if self.has_changed() and not self.instance.pk and start < get_now():
            raise forms.ValidationError(gettext("Start cannot be in the past."))
        return start

    def clean(self):
        cd = super().clean()
        start = self.cleaned_data.get("start")
        end = self.cleaned_data.get("end")
        if self.has_changed() and start and end and start >= end:
            self.add_error("end", gettext("End time has to be after start time."))
        if start and end and (end - start) > timedelta(days=14):
            self.add_error(
                "end",
                gettext(
                    "Duration is too long - is it a mistake? 14 days is max, but anything lasting more than a few "
                    "days should perhaps be split up into several smaller events."
                ),
            )
        return cd

    def clean_DELETE(self):
        delete = self.cleaned_data.get("DELETE")
        if (
            delete
            and self.instance
            and self.instance.recurrence_id
            and not self.instance.recurrence_auto
        ):
            raise forms.ValidationError(
                "You cannot delete this date because it serves as the start of an automatic recurrence. Instead, remove the automatic recurrence and then delete this. Or mark this specific date cancelled."
            )
        return delete

    class Meta:
        model = models.EventTime
        fields = ["start", "end", "is_cancelled"]


class EventTimeUpdateForm(EventTimeForm):
    class Meta(EventTimeForm.Meta):
        fields = EventTimeForm.Meta.fields + ["is_cancelled"]


class EventUpdateImageForm(forms.ModelForm):
    cover_image = forms.BooleanField(
        widget=forms.CheckboxInput(), required=False, initial=True
    )
    extra_images = forms.BooleanField(
        widget=forms.CheckboxInput(), required=False, initial=False
    )

    class Meta:
        model = models.Event
        fields = ()


class EventImageForm(forms.ModelForm):
    image = forms.ImageField(
        widget=ImageInput,
        label=_("Image file"),
        help_text=_(
            "Allowed formats: JPEG, PNG, GIF. Please upload high resolution (>1000 pixels wide). "
        ),
    )

    class Meta:
        model = models.EventImage
        fields = ("image",)


class EventLinkForm(forms.ModelForm):
    class Meta:
        model = models.EventLink
        fields = ("link",)


class EventRecurrenceForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance:
            self.fields["interval_type"].initial = self.instance.recurrence_type

    interval_type = forms.ChoiceField(
        choices=[("", "----")] + models.EventRecurrence.RECURRENCE_TYPES,
        required=True,
        label="Hur ofta",
    )

    end = forms.DateField(
        required=False,
        widget=widgets.DateWidget(),
        label="Upprepa till och med",
        help_text="Lämna tomt om det fortsätter tills vidare.",
    )

    def save(self, commit=True):
        recurrence = super().save(commit=commit)
        for field_name, __ in models.EventRecurrence.RECURRENCE_TYPES:
            setattr(recurrence, field_name, False)
        setattr(recurrence, self.cleaned_data["interval_type"], True)
        return recurrence

    class Meta:
        model = models.EventRecurrence
        fields = ("end",)


class EventRecurrenceUpdateForm(EventRecurrenceForm):
    def __init__(self, *args, **kwargs):
        self.event = kwargs.pop("event")
        super().__init__(*args, **kwargs)
        self.fields["event_time_anchor"].queryset = models.EventTime.objects.filter(
            Q(recurrence=None) | Q(recurrence_anchors__id__gt=0),
            event=self.event,
        )

    event_time_anchor = forms.ModelChoiceField(
        models.EventTime.objects.none(),
        label=_("Starting day"),
        help_text=_(
            "Choose the occurrence that will be repeated. To select a newly created date and time, you need to save and re-visit this page."
        ),
    )

    class Meta(EventRecurrenceForm.Meta):
        fields = ("end", "event_time_anchor")


class EventRecurrenceTimesForm(forms.ModelForm):
    start = forms.SplitDateTimeField(
        widget=widgets.SplitDateTimeWidget(), label="Börjar"
    )
    end = forms.SplitDateTimeField(
        widget=widgets.SplitDateTimeWidget(), required=False, label="Slutar"
    )
    description = forms.CharField(
        required=False,
        label=_("Unique description"),
        widget=forms.Textarea(
            attrs={
                "placeholder": _(
                    "Enter a unique description to be displayed in place of the general event description..."
                ),
                "class": "event-recurrence-times-description",
            },
        ),
    )

    def clean_end(self):
        start = self.cleaned_data.get("start")
        end = self.cleaned_data.get("end")
        if start and end and start >= end:
            raise forms.ValidationError(gettext("End time has to be after start time."))
        return end

    class Meta:
        model = models.EventTime
        fields = ["start", "end", "description", "is_cancelled"]


class OpeningHoursForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance:
            self.fields["interval_type"].initial = (
                self.instance.recurrence_type
                or models.Recurrence.RECURRENCE_TYPES[0][0]
            )

    interval_type = forms.ChoiceField(
        choices=[("", "----")] + models.Recurrence.RECURRENCE_TYPES,
        required=True,
        initial=models.Recurrence.RECURRENCE_TYPES[0][0],
        label="Hur ofta",
    )

    def save(self, commit=True):
        recurrence = super().save(commit=commit)
        for field_name, __ in models.Recurrence.RECURRENCE_TYPES:
            setattr(recurrence, field_name, False)
        setattr(recurrence, self.cleaned_data["interval_type"], True)
        recurrence.save()
        return recurrence

    class Meta:
        model = models.OpeningHours
        fields = ["weekday", "opens", "closes"]
        widgets = {
            "opens": forms.TimeInput(attrs={"type": "time"}),
            "closes": forms.TimeInput(attrs={"type": "time"}),
        }


EventTimeFormSet = inlineformset_factory(
    models.Event,
    models.EventTime,
    EventTimeForm,
    extra=5,
    max_num=5,
    min_num=1,
    validate_min=True,
)

EventTimeUpdateFormSet = inlineformset_factory(
    models.Event,
    models.EventTime,
    EventTimeUpdateForm,
    extra=5,
    max_num=20,
    min_num=1,
    validate_min=True,
)

EventImageFormSet = inlineformset_factory(
    models.Event, models.EventImage, EventImageForm, extra=5, max_num=5
)
EventLinkFormSet = inlineformset_factory(
    models.Event, models.EventLink, EventLinkForm, extra=5, max_num=5
)

# This formset is for creating recurrences in events that are created for the
# first time (Event does not have EventTime relations)
EventRecurrenceFormSet = inlineformset_factory(
    models.Event, models.EventRecurrence, EventRecurrenceForm, extra=1, max_num=1
)


class EventRecurrenceUpdateFormSetBase(BaseInlineFormSet):
    def get_form_kwargs(self, index):
        kwargs = super().get_form_kwargs(index)
        kwargs["event"] = self.instance
        return kwargs


# This is for updating EventRecurrence objects when Event object already exists
# and EventTime can be chosen for event_time_anchor
EventRecurrenceUpdateFormSet = inlineformset_factory(
    models.Event,
    models.EventRecurrence,
    EventRecurrenceUpdateForm,
    formset=EventRecurrenceUpdateFormSetBase,
    extra=1,
)

EventRecurrenceTimesFormSet = inlineformset_factory(
    models.Event,
    models.EventTime,
    EventRecurrenceTimesForm,
    extra=0,
    can_delete=True,
)

OpeningHoursFormSet = inlineformset_factory(
    Location,
    models.OpeningHours,
    OpeningHoursForm,
    extra=7,
    can_delete=True,
)
