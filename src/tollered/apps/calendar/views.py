import uuid
from datetime import timedelta
from hashlib import sha1

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count
from django.db.models import Max
from django.db.models import Min
from django.db.models import Q
from django.db.models.expressions import OuterRef
from django.db.models.expressions import Subquery
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.urls.base import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.generic.base import TemplateView
from django.views.generic.detail import DetailView
from django.views.generic.edit import CreateView
from django.views.generic.edit import UpdateView
from django.views.generic.list import ListView
from tollered.apps.calendar.utils import get_now
from tollered.apps.users import email as email_module
from tollered.apps.users import forms as user_forms
from tollered.apps.users.forms import GroupForm
from tollered.apps.users.forms import GroupLinkFormSet
from tollered.apps.users.forms import LocationForm
from tollered.apps.users.models import Group
from tollered.apps.users.models import GroupInvitation as UserGroupInvitation
from tollered.apps.users.models import Location
from ratelimit.decorators import ratelimit

from . import forms
from . import models
from .templatetags import tollered_tags


class IndexView(TemplateView):
    template_name = "calendar/index.html"

    def get(self, request, *args, **kwargs):
        # A very minimal interface for storing user's preference in a session
        if request.GET.get("feature_tag_sphere_toggle"):
            if not request.session.get("feature_tag_sphere_current"):
                request.session["feature_tag_sphere_current"] = True
            elif "feature_tag_sphere_current" in self.request.session:
                del request.session["feature_tag_sphere_current"]
            return redirect("calendar:index")

        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        if self.request.user.is_authenticated:
            user = self.request.user
        else:
            user = None

        c["feature_tag_sphere_current"] = self.request.session.get(
            "feature_tag_sphere_current"
        )

        event_recurrence_lookahead_days = 31

        c["event_recurrences"] = (
            models.EventRecurrence.objects.active(unlisted_except_owner=user)
            .future()
            .filter(
                Q(event__spheres=self.request.sphere)
                | Q(event__spheres__metaspheres=self.request.sphere),
                times__start__lte=get_now()
                + timedelta(days=event_recurrence_lookahead_days),
                times__start__gte=get_now(),  # Not sure why this is necessary,
                # future() does the same
            )
            # The way to select the related PK of the next EventTime object is
            # with a subquery. It's not pretty nor particularly efficient but
            # all of this should be heavily cached.
            .annotate(
                next_time=Subquery(
                    models.EventTime.objects.filter(
                        recurrence=OuterRef("pk"),
                        start__lte=get_now()
                        + timedelta(days=event_recurrence_lookahead_days),
                        start__gte=get_now(),  # Not sure why this is necessary,
                    )
                    .order_by("start")
                    .values("pk")[:1]
                ),
                next__start=Min("times__start"),
            )
            .values(
                "event__name",
                "event__pk",
                "event__venue_name",
                "pk",
                "every_week",
                "biweekly_even",
                "biweekly_odd",
                "first_week_of_month",
                "second_week_of_month",
                "third_week_of_month",
                "last_week_of_month",
                "times__start__week_day",
                # We want to list automatic and non-automatic recurrences
                # separately, so we get the first next date of both
                # Bug fix: This cannot be used since the FIRST occurrence in a
                # series is always recurrence_auto=False.
                # Note: But we probably don't need it since any kind of edit
                # on the day or time will make it unique and appear anyway!
                # "times__recurrence_auto",
                # Selecting cancelled and non-cancelled recurrences like this
                # will force the next cancelled recurring occurrence to show up
                "times__is_cancelled",
                "next_time",
                "next__start",
            )
            .order_by("times__start__week_day")
            .distinct()
        )

        # Calculate a cache key for recurring event list by creating a checksum
        # of a list of "next start". Collision would seem highly unlikely.
        c["event_recurrences_cache_key"] = sha1(
            (" ".join([str(e["next__start"]) for e in c["event_recurrences"]])).encode()
        ).hexdigest()

        c["locations"] = (
            Location.objects.filter(
                Q(events_here__spheres=self.request.sphere)
                | Q(events_here__spheres__metaspheres=self.request.sphere),
                deactivated=False,
                events_here__times__start__gte=get_now() - timedelta(days=1),
                events_here__published=True,
            )
            .values(
                "name",
                "pk",
                latest=Max("events_here__modified"),
                event_count=Count("events_here"),
            )
            .order_by("-latest")
            .distinct()[:30]
        )
        latest_event_time = (
            models.EventTime.objects.all()
            .order_by("-modified")
            .values("modified")
            .first()
        )
        latest_event = (
            models.Event.objects.all().order_by("-modified").values("modified").first()
        )
        some_old_time = timezone.now() - timedelta(days=100)
        c["latest_event_modified"] = max(
            latest_event_time.get("modified") if latest_event_time else some_old_time,
            latest_event.get("modified") if latest_event else some_old_time,
        )
        # --- Tollered front page state -------------------------------------
        # The front page is a week list with a month alternative, filtered by
        # an optional category tag. All of it lives in the querystring so that
        # every view is linkable and the page stays cacheable.
        c["view_mode"] = "month" if self.request.GET.get("v") == "month" else "week"

        active_tag = self.request.GET.get("tag") or None
        known_slugs = {slug for slug, _name in tollered_tags.get_categories()}
        c["active_tag"] = active_tag if active_tag in known_slugs else None
        # Ready-made querystring fragment so a category filter survives a
        # switch between the week and month views.
        c["tag_qs"] = "&tag={}".format(c["active_tag"]) if c["active_tag"] else ""

        try:
            c["week_offset"] = int(self.request.GET.get("w", 0))
        except (TypeError, ValueError):
            c["week_offset"] = 0
        try:
            c["month_offset"] = int(self.request.GET.get("m", 0))
        except (TypeError, ValueError):
            c["month_offset"] = 0

        # Keep the offsets within a sane window so a crafted URL cannot walk
        # the calendar (and the query planner) into the far future.
        c["week_offset"] = max(-52, min(52, c["week_offset"]))
        c["month_offset"] = max(-24, min(24, c["month_offset"]))

        c["groups"] = (
            Group.objects.filter(
                Q(events__spheres=self.request.sphere)
                | Q(events__spheres__metaspheres=self.request.sphere),
                deactivated=False,
                events__published=True,
            )
            .distinct()
            .order_by("name")[:12]
        )

        if self.request.htmx:
            c["base_template_name"] = "base_partial.html"
        else:
            c["base_template_name"] = "base.html"
        return c


class GroupListView(ListView):
    """All groups that have published something in the active sphere."""

    template_name = "calendar/group/list.html"
    model = Group
    context_object_name = "groups"

    def get_queryset(self):
        return (
            Group.objects.filter(
                Q(events__spheres=self.request.sphere)
                | Q(events__spheres__metaspheres=self.request.sphere),
                deactivated=False,
                events__published=True,
            )
            .annotate(event_count=Count("events", distinct=True))
            .distinct()
            .order_by("name")
        )

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        # "Mina grupper": the ones the viewer can actually act on. Shown above
        # the public list so a member lands on their own groups first.
        #
        # A Location is a Group subclass sharing the users_group table, so a
        # bare members= filter returns the viewer's venues too and every new
        # "plats" surfaced under the heading "Mina grupper" -- reported by the
        # client 2026-11-20. Split them the way the group dashboard already
        # does, so each kind sits under its own heading and links to its own
        # edit view.
        #
        # Deliberately NOT applied to the "Alla grupper" queryset above: that
        # one lists whoever has *organised* something, and a venue is allowed
        # to organise. Filtering it would drop a hosting venue from both this
        # page and /locations/, which lists by events held *at* a place.
        if self.request.user.is_authenticated:
            mine = Group.objects.filter(
                members=self.request.user, deactivated=False
            ).distinct()
            c["my_groups"] = mine.groups_only().order_by("name")
            c["my_locations"] = mine.locations().order_by("name")
        else:
            c["my_groups"] = Group.objects.none()
            c["my_locations"] = Group.objects.none()
        if self.request.htmx:
            c["base_template_name"] = "base_partial.html"
        else:
            c["base_template_name"] = "base.html"
        return c


class LocationListView(ListView):
    """All venues that have hosted something in the active sphere."""

    template_name = "calendar/location/list.html"
    model = Location
    context_object_name = "locations"

    def get_queryset(self):
        return (
            Location.objects.filter(
                Q(events_here__spheres=self.request.sphere)
                | Q(events_here__spheres__metaspheres=self.request.sphere),
                deactivated=False,
                events_here__published=True,
            )
            .annotate(event_count=Count("events_here", distinct=True))
            .distinct()
            .order_by("name")
        )

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        if self.request.htmx:
            c["base_template_name"] = "base_partial.html"
        else:
            c["base_template_name"] = "base.html"
        return c


class FeedInstructionView(TemplateView):
    template_name = "calendar/feeds/instructions.html"

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        if self.request.htmx:
            c["base_template_name"] = "base_partial.html"
        else:
            c["base_template_name"] = "base.html"
        c["spheres"] = models.Sphere.get_all_cached()
        return c


class EventDetailView(DetailView):
    template_name = "calendar/event/detail.html"
    model = models.Event
    context_object_name = "event"
    max_days_lookback = 30

    def get_queryset(self):
        qs = super().get_queryset().filter(deleted=False)

        # Once times__end is not nullable, we can solely refer to the end time
        q_visible_to_all = (
            Q(published=True)
            & Q(unlisted=False)
            & Q(
                Q(
                    times__start__gte=timezone.now()
                    - timedelta(days=self.max_days_lookback)
                )
                | Q(
                    times__end__gte=timezone.now()
                    - timedelta(days=self.max_days_lookback)
                )
            )
        )

        if (
            self.request.user
            and self.request.user.is_authenticated
            and not self.request.user.is_staff
        ):
            qs = qs.filter(
                q_visible_to_all
                | Q(owner_user=self.request.user)
                | Q(owner_group__members=self.request.user)
            )
        elif self.request.user and self.request.user.is_staff:
            # Okay that's a bit explicit.. but for staff members, we
            # currently allow all events to be displayed, however they should be
            # filtered by sphere admins at some point, not by is_staff
            qs = qs
        else:
            qs = qs.filter(q_visible_to_all)

        # TODO: The prefetch_related isn't working very well
        qs = qs.select_related("host", "location", "parent_event").prefetch_related(
            "child_events", "times", "images", "times__event"
        )

        # distinct() is necessary, otherwise get() will fail with
        # MultipleObjectsReturned
        return qs.distinct()

    def get_object(self, queryset=None):
        # Upstream recorded an EventVisit here. The analytics app is gone: it
        # forced a session cookie on every anonymous reader purely to count
        # them, which is not a "strictly necessary" cookie, and it had stopped
        # recording anything anyway once the /sv/ URL prefix was dropped.
        return super().get_object(queryset=queryset)

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        if self.request.htmx:
            c["base_template_name"] = "base_partial.html"
        else:
            c["base_template_name"] = "base.html"
        if self.kwargs.get("time_pk", None):
            c["selected_time"] = get_object_or_404(
                models.EventTime.objects.future(),
                pk=self.kwargs["time_pk"],
                event=self.object,
            )
        return c


class EventDetailShortLink(EventDetailView):
    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        return redirect(self.object.get_absolute_url())


class EventProcessFormMixin:
    def get(self, request, *args, **kwargs):
        """Handle GET requests: instantiate a blank version of the form."""
        self.times_form = self.get_times_form_class()(
            instance=self.object,
            queryset=models.EventTime.objects.filter(
                Q(recurrence=None) | Q(recurrence_anchors__id__gt=0)
            ),
        )
        self.links_form = forms.EventLinkFormSet(instance=self.object)
        self.recurrences_form = self.get_recurrencenses_formset_class()(
            instance=self.object
        )
        self.recurrences_times_form = forms.EventRecurrenceTimesFormSet(
            instance=self.object,
            queryset=models.EventTime.objects.exclude(recurrence=None)
            .future()
            .filter(recurrence_anchors=None),
            prefix="recurrence_times",
        )
        return self.render_to_response(self.get_context_data())

    def _create_formset_instances(self, request):
        self.times_form = self.get_times_form_class()(
            data=request.POST, instance=self.object
        )
        self.links_form = forms.EventLinkFormSet(
            data=request.POST, instance=self.object
        )
        self.recurrences_form = self.get_recurrencenses_formset_class()(
            data=request.POST, instance=self.object
        )
        self.recurrences_times_form = forms.EventRecurrenceTimesFormSet(
            data=request.POST,
            instance=self.object,
            prefix="recurrence_times",
            queryset=models.EventTime.objects.exclude(recurrence=None)
            .future()
            .filter(recurrence_anchors=None),
        )

    @method_decorator(ratelimit(key="ip", rate="10/d", method="POST"))
    @method_decorator(ratelimit(key="ip", rate="5/h", method="POST"))
    def post(self, request, *args, **kwargs):
        """
        Handle POST requests: instantiate a form instance with the passed
        POST variables and then check if it's valid.
        """
        form = self.get_form()
        self._create_formset_instances(request)
        if (
            form.is_valid()
            and self.times_form.is_valid()
            and self.links_form.is_valid()
            and self.recurrences_form.is_valid()
            and (
                (not self.object)
                or len(self.recurrences_times_form) == 0
                or self.recurrences_times_form.is_valid()
            )
        ):
            return self.form_valid(form)
        else:
            # print("form errors")
            # print(form.errors)
            # print("times_form errors")
            # print(self.times_form.errors)
            # print("links_form errors")
            # print(self.links_form.errors)
            # print("recurrences_form errors")
            # print(self.recurrences_form.errors)
            # print("recurrences_times_form errors")
            # print(self.recurrences_times_form.errors)
            return self.form_invalid(form)

    @transaction.atomic()
    def form_valid(self, form):  # noqa: max-complexity=13
        # Save the Event object
        self.object = form.save()
        # Saves 'Event.spheres' field separately as it's a m2m relation that
        # needs the initial Event object to be created firstly
        # http://docs.djangoproject.com/en/dev/topics/forms/modelforms/#the-save-method
        form.save_m2m()

        event = self.object

        # We force the origin sphere to be part of the selected spheres
        if not event.spheres.filter(id=event.origin_sphere.id):
            self.object.spheres.add(event.origin_sphere)
        if not event.short_description:
            event.short_description = event.get_short_description()
        if not event.owner_user:
            event.owner_user = self.request.user
        event.save()

        # We need to call this again to re-instantiate the formsets once more
        # with the generated event object.
        self._create_formset_instances(self.request)

        # Maintain this variable in case we should sync automatic recurrences
        event_times_have_changed = False
        event_times_saved = []
        for time_form in self.times_form:
            if time_form.has_changed() and time_form.is_valid():
                instance = time_form.save()
                # This seems to fix a lot of issues with the related manager
                # which does not updated Event.times.all().first() properly
                instance.event.refresh_from_db()
                event_times_have_changed = True
                event_times_saved.append(instance)

        # Delete instances that should be deleted
        for form_to_delete in self.times_form.deleted_forms:
            form_to_delete.instance.delete()

        for link_form in self.links_form:
            if link_form.has_changed() and link_form.is_valid():
                link_form.save()

        for form_to_delete in self.links_form.deleted_forms:
            form_to_delete.instance.delete()

        if form.cleaned_data["recurrence_choice"]:
            for cnt, recurrence_form in enumerate(self.recurrences_form):
                if not recurrence_form.is_valid():
                    # At this point, we are actually a bit confused if this
                    # form is not valid...
                    print(
                        "Form not valid so continuing - this should not normally happen."
                    )
                    # continue

                # We need to validate forms before we can delete them, so
                # unfortunately, invalid objects have to be deleted in a
                # different way
                if self.recurrences_form._should_delete_form(recurrence_form):
                    recurrence_form.instance.times.past().update(recurrence=None)
                    recurrence_form.instance.delete()
                    continue

                recurrence_has_changed = False
                # 1. If the recurrence has changed, then we want to sync events
                # again.
                # 2. If the anchor event time has changed and the form contains
                # an existing instance, then we want to sync it
                if recurrence_form.has_changed():
                    recurrence_has_changed = True
                    recurrence = recurrence_form.save(commit=False)
                    recurrence.event = event

                    # If the form does not contain an event_time_anchor (which
                    # the creation form doesn't), then use the corresponding
                    # index of a saved event time.
                    if "event_time_anchor" not in recurrence_form.cleaned_data:
                        recurrence.event_time_anchor = event_times_saved[cnt]

                    recurrence.save()
                elif event_times_have_changed and recurrence_form.instance.pk:
                    recurrence_has_changed = True
                    recurrence = recurrence_form.instance

                if recurrence_has_changed:
                    if recurrence.event_time_anchor:
                        existing_anchor = recurrence.event_time_anchor.id
                    else:
                        existing_anchor = None
                    # Ensure that everything in the past is kept and marked
                    # as no longer automatically updated
                    recurrence.times.all().past().update(recurrence_auto=False)
                    recurrence.times.all().future().filter(
                        recurrence_auto=True
                    ).exclude(id=existing_anchor).delete()
                    recurrence.sync()
        else:
            # We have chosen to not repeat the event, so we will delete all
            # automatically created recurrence times.
            if self.object.pk:
                for recurrence in self.object.recurrences.all():
                    recurrence.event_time_anchor.recurrence = None
                    recurrence.event_time_anchor.save()
                    # Delete all future recurrences
                    recurrence.times.all().future().delete()
                    # Ensure that everything in the past is kept and marked
                    # as no longer automatically updated
                    recurrence.times.all().past().update(recurrence_auto=False)

        for recurrence_time_form in self.recurrences_times_form:
            if recurrence_time_form.has_changed() and recurrence_time_form.is_valid():
                times = recurrence_time_form.save(commit=False)
                times.recurrence_auto = False
                times.save()
        for form_to_delete in self.recurrences_times_form.deleted_forms:
            form_to_delete.instance.delete()

        return self.get_success_url()

    def form_invalid(self, form):
        self.forms_had_errors = True
        return super().form_invalid(form)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        c["times"] = self.times_form
        c["links"] = self.links_form
        c["recurrences"] = self.recurrences_form
        c["recurrences_times"] = self.recurrences_times_form
        c["forms_had_errors"] = getattr(self, "forms_had_errors", False)
        return c

    def get_initial(self):
        initial = super().initial
        if not self.object:
            current_sphere = models.Sphere.objects.filter(
                id=self.request.sphere.id
            ).first()
            initial["spheres"] = [current_sphere]
            initial["origin_sphere"] = current_sphere
        return initial

    def get_times_form_class(self):
        return forms.EventTimeFormSet

    def get_recurrencenses_formset_class(self):
        return forms.EventRecurrenceFormSet


class EventCreateView(EventProcessFormMixin, CreateView):
    template_name = "calendar/event/create.html"
    model = models.Event
    form_class = forms.CreateEventForm

    def get_success_url(self):
        # This should be moved somewhere else, currently we just execute
        # moderation steps on creation of new events
        self.object.reset_moderation()

        messages.success(
            self.request,
            _(
                "Event '{event_name}' was created but not yet published. The next step is to add images."
            ).format(event_name=self.object.name),
        )
        return redirect("calendar:event_images_update", pk=self.object.pk)

    @method_decorator(login_required)
    def dispatch(self, *args, **kwargs):
        self.object = None
        return super().dispatch(*args, **kwargs)


class EventUpdateView(EventProcessFormMixin, UpdateView):
    template_name = "calendar/event/update.html"
    model = models.Event
    form_class = forms.EventForm

    @method_decorator(login_required)
    def dispatch(self, *args, **kwargs):
        self.object = self.get_object()
        return super().dispatch(*args, **kwargs)

    def get_success_url(self):
        messages.success(
            self.request,
            _("Event '{event_name}' was updated").format(event_name=self.object.name),
        )
        return redirect("calendar:event_dashboard")

    def get_queryset(self):
        qs = (
            super()
            .get_queryset()
            .filter(deleted=False)
            .editable_by_user(self.request.user)
        )
        return qs

    def get_times_form_class(self):
        return forms.EventTimeUpdateFormSet

    def get_recurrencenses_formset_class(self):
        return forms.EventRecurrenceUpdateFormSet


class EventImagesUpdateView(UpdateView):
    form_class = forms.EventUpdateImageForm
    template_name = "calendar/event/update_images.html"
    model = models.Event

    @method_decorator(login_required)
    def dispatch(self, *args, **kwargs):
        self.object = self.get_object()
        return super().dispatch(*args, **kwargs)

    def get_queryset(self):
        qs = (
            super()
            .get_queryset()
            .filter(deleted=False)
            .editable_by_user(self.request.user)
        )
        return qs

    def get(self, request, *args, **kwargs):
        """Handle GET requests: instantiate a blank version of the form."""
        self.images_form = forms.EventImageFormSet(
            prefix="images", instance=self.object
        )
        return self.render_to_response(self.get_context_data())

    @method_decorator(ratelimit(key="ip", rate="10/d", method="POST"))
    @method_decorator(ratelimit(key="ip", rate="5/h", method="POST"))
    def post(self, request, *args, **kwargs):
        """
        Handle POST requests: instantiate a form instance with the passed
        POST variables and then check if it's valid.
        """
        form = self.get_form()
        self.images_form = forms.EventImageFormSet(
            prefix="images",
            data=request.POST,
            files=request.FILES,
            instance=self.object,
        )
        if form.is_valid() and self.images_form.is_valid():
            return self.form_valid(form)
        else:
            return self.form_invalid(form)

    def form_valid(self, form):
        self.images_form.save(commit=True)
        for obj in getattr(self.images_form, "deleted_objects", []):
            if obj.pk:
                obj.delete()

        return self.get_success_url()

    def get_success_url(self):
        if self.object.published:
            messages.success(
                self.request,
                _("Images for '{event_name}' were updated").format(
                    event_name=self.object.name
                ),
            )
            return redirect("calendar:event_dashboard")
        else:
            messages.success(
                self.request,
                _("You have created '{event_name}', please have a look below.").format(
                    event_name=self.object.name
                ),
            )
            return redirect("calendar:event_detail", pk=self.object.pk)

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        c["images"] = self.images_form
        c["forms_had_errors"] = getattr(self, "forms_had_errors", False)
        return c


class EventCancelView(UpdateView):
    template_name = "calendar/event/cancel.html"
    model = models.Event
    form_class = forms.EventCancelForm

    @method_decorator(login_required)
    def dispatch(self, *args, **kwargs):
        self.object = self.get_object()
        return super().dispatch(*args, **kwargs)

    def form_valid(self, form):
        form.save()
        if form.cleaned_data["is_cancelled"]:
            messages.success(
                self.request,
                _("Event '{event_name}' was cancelled.").format(
                    event_name=self.object.name
                ),
            )
        else:
            messages.success(
                self.request,
                _("Event '{event_name}' was un-cancelled.").format(
                    event_name=self.object.name
                ),
            )
        return redirect("calendar:event_dashboard")

    def get_queryset(self):
        qs = (
            super()
            .get_queryset()
            .filter(deleted=False)
            .editable_by_user(self.request.user)
        )
        return qs


class EventPublishView(UpdateView):
    template_name = "calendar/event/publish.html"
    model = models.Event
    form_class = forms.EventPublishForm

    @method_decorator(login_required)
    def dispatch(self, *args, **kwargs):
        self.object = self.get_object()
        return super().dispatch(*args, **kwargs)

    @method_decorator(ratelimit(key="ip", rate="10/d", method="POST"))
    @method_decorator(ratelimit(key="ip", rate="5/h", method="POST"))
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        event = form.save()
        if event.published:
            messages.success(
                self.request,
                _("Event '{event_name}' was published.").format(
                    event_name=self.object.name
                ),
            )
        else:
            messages.success(
                self.request,
                _("Event '{event_name}' was unpublished.").format(
                    event_name=self.object.name
                ),
            )
        return redirect("calendar:event_dashboard")

    def get_queryset(self):
        qs = (
            super()
            .get_queryset()
            .filter(deleted=False)
            .editable_by_user(self.request.user)
        )
        return qs


class EventDeleteView(UpdateView):
    template_name = "calendar/event/delete.html"
    model = models.Event
    form_class = forms.EventDeleteForm

    @method_decorator(login_required)
    def dispatch(self, *args, **kwargs):
        self.object = self.get_object()
        return super().dispatch(*args, **kwargs)

    @method_decorator(ratelimit(key="ip", rate="10/d", method="POST"))
    @method_decorator(ratelimit(key="ip", rate="5/h", method="POST"))
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        form.save()
        if form.cleaned_data["deleted"]:
            messages.success(
                self.request,
                _("Event '{event_name}' was deleted.").format(
                    event_name=self.object.name
                ),
            )
        else:
            messages.success(
                self.request,
                _(
                    "Event '{event_name}' was kept, you did not confirm to delete it."
                ).format(event_name=self.object.name),
            )
        return redirect("calendar:event_dashboard")

    def get_queryset(self):
        qs = (
            super()
            .get_queryset()
            .filter(deleted=False)
            .owned_by_user(self.request.user)
        )
        return qs


class EventDuplicateView(UpdateView):
    template_name = "calendar/event/duplicate.html"
    model = models.Event
    form_class = forms.EventDuplicateForm

    @method_decorator(login_required)
    def dispatch(self, *args, **kwargs):
        self.object = self.get_object()
        return super().dispatch(*args, **kwargs)

    def form_valid(self, form):
        new_event = form.save()
        messages.success(
            self.request,
            _(
                "Event '{event_name}' was duplicated. Here is the copied event, please adjust the date."
            ).format(event_name=self.object.name),
        )
        return redirect("calendar:event_detail", pk=new_event.pk)

    def get_queryset(self):
        qs = (
            super()
            .get_queryset()
            .filter(deleted=False)
            .editable_by_user(self.request.user)
        )
        return qs


class EventBaseListView(ListView):
    template_name = "calendar/event/list.html"
    model = models.EventTime
    context_object_name = "event_times"
    max_days_backwards = 365
    max_days_forwards = 365

    def dispatch(self, request, *args, **kwargs):
        sphere_id = kwargs.get("sphere_id", None)
        tag_property_id = kwargs.get("tag_property_id", None)
        self.sphere = None
        self.feature_tag = None
        self.tag_slug = kwargs.get("tag", None)
        if sphere_id:
            self.sphere = get_object_or_404(models.Sphere, pk=sphere_id)
        if tag_property_id:
            self.feature_tag = get_object_or_404(
                models.TagProperty, enabled=True, id=tag_property_id
            )
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        qs = super().get_queryset()

        if not self.request.user or not self.request.user.is_staff:
            q_visible_to_all = Q(event__published=True)
            if self.request.user.is_authenticated:
                qs = qs.filter(
                    q_visible_to_all
                    | Q(event__owner_user=self.request.user)
                    | Q(event__owner_group__members=self.request.user)
                )
            else:
                qs = qs.filter(q_visible_to_all)

        if self.sphere:
            qs = qs.filter(
                Q(event__spheres=self.sphere)
                | Q(event__spheres__metaspheres=self.sphere)
            )

        if self.feature_tag:
            qs = qs.filter(event__tags__slug=self.tag_slug)

        qs = qs.distinct()

        return qs

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        c["sphere"] = self.sphere
        c["feature_tag"] = self.feature_tag
        c["tag_slug"] = self.tag_slug
        if self.request.htmx:
            c["base_template_name"] = "base_partial.html"
        else:
            c["base_template_name"] = "base.html"
        return c


class EventListView(EventBaseListView):
    """
    This lists all Event objects -- BUT! Notice that the listing is happening
    via the EventTime relation. We are only ever interested in listing events
    from their occurrence in time, past present or future. The essential feature
    of the list is to be chronological.
    """

    template_name = "calendar/event/list.html"
    model = models.EventTime
    context_object_name = "event_times"
    max_days_backwards = 365
    max_days_forwards = 365

    def dispatch(self, request, *args, **kwargs):
        self.pivot_date = kwargs.get("pivot_date", None)
        if not self.pivot_date:
            self.pivot_date = timezone.now().date()

        self.pivot_date_end = self.pivot_date + timedelta(days=7)

        self.lower_bound = timezone.now().date() - timedelta(
            days=self.max_days_backwards
        )
        self.upper_bound = timezone.now().date() + timedelta(
            days=self.max_days_forwards
        )

        if not (self.lower_bound < self.pivot_date < self.upper_bound):
            raise Http404("Date lookup not allowed")

        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        qs = super().get_queryset()

        qs = qs.filter(start__gte=self.pivot_date, start__lte=self.pivot_date_end)

        return qs

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        c["lower_bound"] = self.lower_bound
        c["upper_bound"] = self.upper_bound
        c["pivot_date"] = self.pivot_date
        c["pivot_date_end"] = self.pivot_date_end
        c["pivot_date_next"] = self.pivot_date_end
        c["pivot_date_previous"] = self.pivot_date - timedelta(days=7)
        return c


class EventSearchView(EventBaseListView):
    """
    This list view uses search terms and doesn't browse by date.

    It's used for tags and search queries.
    """

    template_name = "calendar/event/search.html"
    paginate_by = 50

    def get_queryset(self):
        qs = super().get_queryset()

        # Free-text search from the masthead search box. Upstream only
        # supported tag filtering; the Tollered design puts a search field on
        # every page, so it needs to actually search something.
        query = (self.request.GET.get("q") or "").strip()
        if query:
            qs = qs.filter(
                Q(event__name__icontains=query)
                | Q(event__description__icontains=query)
                | Q(event__short_description__icontains=query)
                | Q(event__venue_name__icontains=query)
                | Q(event__location__name__icontains=query)
                | Q(event__host__name__icontains=query)
                | Q(event__tags__name__icontains=query)
            ).distinct()

        # Upcoming first when searching; the "latest first" ordering upstream
        # uses makes sense for tag archives, not for a lookup.
        if query:
            qs = qs.filter(start__gte=get_now() - timedelta(days=1)).order_by(
                "start", "end"
            )
        else:
            qs = qs.order_by("-start", "-end")
        return qs

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        c["query"] = (self.request.GET.get("q") or "").strip()
        return c


class EventDashboardView(ListView):
    """
    This lists all Event objects -- BUT! Notice that the listing is happening
    via the EventTime relation. We are only ever interested in listing events
    from their occurrence in time, past present or future. The essential feature
    of the list is to be chronological.
    """

    template_name = "calendar/event/dashboard.html"
    model = models.Event
    context_object_name = "events"

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        qs = super().get_queryset().filter(deleted=False)
        qs = (
            qs.filter(
                Q(owner_user=self.request.user)
                | Q(owner_group__members=self.request.user)
                | Q(location__members=self.request.user)
                | Q(host__members=self.request.user)
            )
            .annotate(next=Min("times__start"))
            .order_by("-next")
            .distinct()
        )
        return qs


def set_sphere_session(request, pk):
    get_object_or_404(models.Sphere.objects.active().display_in_menu(), pk=pk)
    request.session["tollered_sphere"] = pk

    next_url = request.GET.get("next")
    if not next_url:
        next_url = reverse("calendar:index")
    return redirect(next_url)


class GroupDetailView(DetailView):
    template_name = "calendar/group/detail.html"

    def get(self, request, *args, **kwargs):
        # A Location shares its primary key with the Group row underneath it,
        # so every venue answered on /group/<pk>/ as well as /location/<pk>/ --
        # two URLs, two templates, one object, with the group template
        # describing a venue as though it were a club.
        #
        # Redirect rather than 404: the "Alla grupper" chips on /groups/ link
        # here for anyone who has *organised* something, venues included, and
        # those links should keep working. 301 so the duplicate drops out of
        # the index instead of competing with the real page.
        self.object = self.get_object()
        if Location.objects.filter(pk=self.object.pk).exists():
            return redirect(
                "calendar:location_detail", pk=self.object.pk, permanent=True
            )
        context = self.get_context_data(object=self.object)
        return self.render_to_response(context)

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        if self.request.htmx:
            c["base_template_name"] = "base_partial.html"
        else:
            c["base_template_name"] = "base.html"
        return c

    def get_queryset(self):
        return Group.objects.filter(deactivated=False)


class GroupDashboardView(ListView):
    """
    This lists all Event objects -- BUT! Notice that the listing is happening
    via the EventTime relation. We are only ever interested in listing events
    from their occurrence in time, past present or future. The essential feature
    of the list is to be chronological.
    """

    template_name = "calendar/group/dashboard.html"
    model = Group
    context_object_name = "groups"

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        qs = (
            super()
            .get_queryset()
            .filter(deactivated=False)
            .prefetch_related("location")
        )
        if not self.request.user.is_superuser:
            qs = qs.filter(members=self.request.user)
        return qs


class LocationDetailView(DetailView):
    template_name = "calendar/location/detail.html"
    context_object_name = "location"

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        if self.request.htmx:
            c["base_template_name"] = "base_partial.html"
        else:
            c["base_template_name"] = "base.html"
        return c

    def get_queryset(self):
        return Location.objects.filter(deactivated=False)


class GroupUpdateMixin:
    """Used for updating both groups and locations"""

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        self.object = self.get_object(self.get_queryset())
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        self.links_form = GroupLinkFormSet(instance=self.object, prefix="links_form")
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        c["links"] = self.links_form
        return c


class GroupUpdateView(GroupUpdateMixin, UpdateView):
    template_name = "calendar/group/update.html"
    context_object_name = "group"
    model = Group
    form_class = GroupForm

    def get_queryset(self):
        qs = super().get_queryset().filter(deactivated=False)
        if not self.request.user.is_superuser:
            qs = qs.filter(members=self.request.user)
        return qs

    @method_decorator(ratelimit(key="ip", rate="10/d", method="POST"))
    @method_decorator(ratelimit(key="ip", rate="5/h", method="POST"))
    def post(self, request, *args, **kwargs):
        form = self.get_form()
        self.links_form = GroupLinkFormSet(
            data=request.POST, instance=self.object, prefix="links_form"
        )
        if form.is_valid() and self.links_form.is_valid():
            return self.form_valid(form)
        else:
            return self.form_invalid(form)

    def form_valid(self, form):
        group = form.save()
        self.links_form.save()
        messages.success(
            self.request,
            _("Group '{name}' was updated.").format(name=group.name),
        )
        return redirect("calendar:group_dashboard")


class LocationUpdateView(GroupUpdateMixin, UpdateView):
    template_name = "calendar/location/update.html"
    context_object_name = "location"
    model = Location
    form_class = LocationForm

    def get_queryset(self):
        qs = super().get_queryset().filter(deactivated=False)
        if not self.request.user.is_superuser:
            qs = qs.filter(members=self.request.user)
        return qs

    def form_valid(self, form):
        location = form.save()
        self.links_form.save(commit=True)
        self.opening_hours_form.save(commit=True)
        for obj in getattr(self.opening_hours_form, "deleted_objects", []):
            if obj.pk:
                obj.delete()
        messages.success(
            self.request,
            _("Location '{location_name}' was updated.").format(
                location_name=location.name
            ),
        )
        return redirect("calendar:group_dashboard")

    def get(self, request, *args, **kwargs):
        """Handle GET requests: instantiate a blank version of the form."""
        self.opening_hours_form = forms.OpeningHoursFormSet(
            prefix="opening_hours", instance=self.object
        )
        return super().get(request, *args, **kwargs)

    @method_decorator(ratelimit(key="ip", rate="10/d", method="POST"))
    @method_decorator(ratelimit(key="ip", rate="5/h", method="POST"))
    def post(self, request, *args, **kwargs):
        form = self.get_form()
        self.links_form = GroupLinkFormSet(
            data=request.POST, instance=self.object, prefix="links_form"
        )
        self.opening_hours_form = forms.OpeningHoursFormSet(
            prefix="opening_hours",
            data=request.POST,
            instance=self.object,
        )
        if (
            form.is_valid()
            and self.links_form.is_valid()
            and self.opening_hours_form.is_valid()
        ):
            return self.form_valid(form)
        else:
            return self.form_invalid(form)

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        c["opening_hours"] = self.opening_hours_form
        return c


class GroupMembersView(DetailView):
    """
    Members of a group, with the invite form.

    Only members (and superusers) see this: membership is the site's
    permission concept, so the member list is not public.
    """

    template_name = "calendar/group/members.html"
    context_object_name = "group"

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        qs = Group.objects.filter(deactivated=False)
        if not self.request.user.is_superuser:
            qs = qs.filter(members=self.request.user)
        return qs

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        c["members"] = self.object.members.all().order_by("nick", "email")
        invitations = list(self.object.invitations.open().order_by("-created"))
        for invitation in invitations:
            invitation.share_url = self.request.build_absolute_uri(
                reverse(
                    "calendar:group_invite_accept",
                    kwargs={"token": invitation.token},
                )
            )
        c["invitations"] = invitations
        c["invite_form"] = kwargs.get("invite_form") or user_forms.GroupInviteForm(
            group=self.object
        )
        c["is_member"] = self.object.members.filter(pk=self.request.user.pk).exists()
        # A Location is a Group, and this page serves both, so the wording has
        # to follow the row rather than the URL it was reached through.
        c["is_location"] = Location.objects.filter(pk=self.object.pk).exists()
        c["is_last_member"] = c["is_member"] and self.object.members.count() == 1
        if self.request.htmx:
            c["base_template_name"] = "base_partial.html"
        else:
            c["base_template_name"] = "base.html"
        return c

    @method_decorator(
        ratelimit(
            group="tollered_invite", key="user", rate="20/d", method="POST", block=True
        )
    )
    def post(self, request, *args, **kwargs):
        self.object = self.get_object()

        if "leave" in request.POST:
            return self._leave(request)
        if "resend" in request.POST:
            return self._resend(request, request.POST["resend"])
        if "cancel" in request.POST:
            return self._cancel(request, request.POST["cancel"])

        form = user_forms.GroupInviteForm(request.POST, group=self.object)
        if not form.is_valid():
            context = self.get_context_data(object=self.object, invite_form=form)
            return self.render_to_response(context)

        email = form.cleaned_data["email"]
        # Re-inviting replaces the old token rather than leaving two live
        # links pointing at the same grant.
        UserGroupInvitation.objects.filter(
            group=self.object, email=email, accepted=None
        ).delete()
        invitation = UserGroupInvitation.objects.create(
            group=self.object, email=email, invited_by=request.user
        )
        email_module.GroupInvite(request, invitation=invitation).send_with_feedback(
            success_msg="Inbjudan skickad till {}.".format(email)
        )
        return redirect("calendar:group_members", pk=self.object.pk)

    def _open_invitation(self, pk):
        """An unaccepted invitation belonging to *this* group, or None.

        Scoped to self.object so a member of one group cannot resend or cancel
        another group's invitation by posting its id.
        """
        return self.object.invitations.filter(pk=pk, accepted=None).first()

    def _resend(self, request, pk):
        invitation = self._open_invitation(pk)
        if not invitation:
            messages.error(request, "Inbjudan finns inte längre.")
            return redirect("calendar:group_members", pk=self.object.pk)

        # Issue a fresh token and restart the clock. Resending the old one
        # would keep the original expiry, so a nearly-expired invitation would
        # arrive already useless.
        invitation.token = uuid.uuid4()
        invitation.created = timezone.now()
        invitation.save(update_fields=["token", "created"])

        email_module.GroupInvite(request, invitation=invitation).send_with_feedback(
            success_msg="Inbjudan skickades igen till {}.".format(invitation.email)
        )
        return redirect("calendar:group_members", pk=self.object.pk)

    def _cancel(self, request, pk):
        invitation = self._open_invitation(pk)
        if not invitation:
            messages.error(request, "Inbjudan finns inte längre.")
            return redirect("calendar:group_members", pk=self.object.pk)

        email = invitation.email
        # Deleted rather than flagged: the point of cancelling is that the link
        # in the recipient's inbox stops working.
        invitation.delete()
        messages.success(request, "Inbjudan till {} är återkallad.".format(email))
        return redirect("calendar:group_members", pk=self.object.pk)

    def _leave(self, request):
        group = self.object
        if not group.members.filter(pk=request.user.pk).exists():
            return redirect("calendar:group_list")

        is_last = group.members.count() == 1

        # Leaving as the last member used to succeed silently, and left the
        # group ownerless: still listed, still named as the organiser of its
        # events, but editable by nobody. The members page is members-only, so
        # it could not even be rescued by inviting someone -- only an admin
        # could touch it again. Seven such rows exist from seeded data.
        #
        # So: ask first, and if they go ahead, take the group out of
        # circulation rather than leave it stranded. Deactivating is
        # reversible from the admin; deleting would not be, and would take the
        # name off events that really were arranged by them.
        if is_last and "leave_confirm" not in request.POST:
            context = self.get_context_data(object=group)
            context["confirm_last_leave"] = True
            return self.render_to_response(context)

        group.members.remove(request.user)
        if is_last:
            group.deactivated = True
            group.save(update_fields=["deactivated"])
            messages.success(
                request,
                "Du var den sista medlemmen, så {} är nu dold från kalendern. "
                "Händelserna ligger kvar. Hör av dig om den ska tillbaka.".format(
                    group.name
                ),
            )
        else:
            messages.success(request, "Du är inte längre med i {}.".format(group.name))
        return redirect("calendar:group_list")


class GroupInvitationAcceptView(TemplateView):
    """
    Landing page for an invitation link.

    Renders what is being offered and by whom, then joins on POST. A GET never
    changes anything — mail clients and link scanners routinely fetch URLs, and
    a scanner should not be able to join someone to a group.
    """

    template_name = "calendar/group/invite_accept.html"

    def get_invitation(self):
        return (
            UserGroupInvitation.objects.filter(token=self.kwargs["token"])
            .select_related("group", "invited_by")
            .first()
        )

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        invitation = self.get_invitation()
        c["invitation"] = invitation
        c["group"] = invitation.group if invitation else None
        c["can_accept"] = bool(
            invitation
            and invitation.is_open
            and invitation.can_be_accepted_by(self.request.user)
        )
        c["already_member"] = bool(
            invitation
            and self.request.user.is_authenticated
            and invitation.group.members.filter(pk=self.request.user.pk).exists()
        )
        c["base_template_name"] = "base.html"
        return c

    def post(self, request, *args, **kwargs):
        invitation = self.get_invitation()
        if not invitation or not invitation.is_open:
            messages.error(request, "Inbjudan gäller inte längre.")
            return redirect("calendar:group_list")
        if not invitation.can_be_accepted_by(request.user):
            messages.error(
                request,
                "Inbjudan gäller adressen {}. Logga in med den adressen för att gå med.".format(
                    invitation.email
                ),
            )
            return redirect("calendar:group_invite_accept", token=invitation.token)

        invitation.accept(request.user)
        messages.success(request, "Du är nu med i {}.".format(invitation.group.name))
        return redirect("calendar:group_members", pk=invitation.group.pk)
