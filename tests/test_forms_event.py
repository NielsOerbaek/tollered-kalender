"""
The event form.

This was rebuilt from a table of nested collapsibles into titled sections, and
several fields changed shape at once, so it gets a round-trip test rather than
only field-by-field checks.

Spec:
  - On a single-sphere install the sphere fields are hidden and answered
    automatically, but still post.
  - Categories come from TOLLERED_CATEGORIES and survive a save; an unmapped
    tag already on the event is preserved rather than stripped.
  - Host fields are on the *base* form, so a group can be changed on update
    and not only chosen at creation.
  - Dates and times render as native inputs with values the browser accepts:
    ISO for date, 24-hour HH:MM for time. The Swedish locale's own format
    would be silently rejected by <input type="date">.
  - Loading an event and posting it straight back changes nothing.
"""

import re

import pytest
from django.urls import reverse
from tollered.apps.calendar.forms import CreateEventForm
from tollered.apps.calendar.forms import EventForm
from tollered.apps.calendar.forms import EventTimeForm
from tollered.apps.calendar.models import EventTime


# --- spheres ----------------------------------------------------------------


@pytest.mark.django_db
def test_single_sphere_hides_the_calendar_question(
    default_sphere, single_user, categories
):
    from tollered.apps.calendar.models import Sphere

    Sphere.objects.exclude(pk=default_sphere.pk).delete()

    form = EventForm(user=single_user)
    assert form.single_sphere is True
    assert form.fields["origin_sphere"].widget.is_hidden
    assert form.fields["origin_sphere"].initial == default_sphere.pk


@pytest.mark.django_db
def test_several_spheres_ask_the_question(default_sphere, single_user, categories):
    from tollered.apps.calendar.models import Sphere

    Sphere.objects.create(name="Grannbyn")

    form = EventForm(user=single_user)
    assert form.single_sphere is False
    assert not form.fields["origin_sphere"].widget.is_hidden


# --- categories -------------------------------------------------------------


@pytest.mark.django_db
def test_categories_are_offered_in_configured_order(
    default_sphere, single_user, categories
):
    from django.conf import settings

    form = CreateEventForm(user=single_user)
    offered = [label for _v, label in form.fields["tags"].choices]
    assert offered == [name for _slug, name in settings.TOLLERED_CATEGORIES]


@pytest.mark.django_db
def test_choice_values_are_names_not_slugs(default_sphere, single_user, categories):
    """
    taggit's .set() matches on name. Posting slugs would create a second tag
    whose own slug gets a numeric suffix — which is exactly what happened when
    the demo data was first written.
    """
    form = CreateEventForm(user=single_user)
    values = [value for value, _label in form.fields["tags"].choices]
    assert "Loppis" in values
    assert "loppis" not in values


# --- host -------------------------------------------------------------------


@pytest.mark.django_db
def test_host_fields_exist_on_the_update_form(
    default_sphere, single_event, single_user, categories
):
    """Upstream put these on CreateEventForm only, so a group could be set
    once and never changed."""
    form = EventForm(instance=single_event, user=single_user)
    for field in ("host", "new_host", "host_choice"):
        assert field in form.fields


@pytest.mark.django_db
def test_host_choice_is_preselected_from_the_event(
    default_sphere, event_factory, single_user, group, categories
):
    event = event_factory(name="Med grupp", host=group)
    form = EventForm(instance=event, user=single_user)
    assert form.initial["host_choice"] == EventForm.HOST_EXISTING
    assert form.initial["host"] == group.pk


@pytest.mark.django_db
def test_host_queryset_is_limited_to_your_groups(
    default_sphere, single_user, group, other_group, categories
):
    form = EventForm(user=single_user)
    allowed = set(form.fields["host"].queryset.values_list("pk", flat=True))
    assert group.pk in allowed
    assert other_group.pk not in allowed, "must not offer someone else's group"


# --- native pickers ---------------------------------------------------------


@pytest.mark.django_db
def test_date_and_time_render_as_native_inputs(default_sphere, single_event):
    event_time = single_event.times.first()
    html = str(EventTimeForm(instance=event_time)["start"])

    assert 'type="date"' in html
    assert 'type="time"' in html
    assert "<select" not in html, "upstream used 25 hour + 60 minute selects"


@pytest.mark.django_db
def test_date_value_is_iso_and_time_is_24h(default_sphere, single_event):
    """
    <input type="date"> requires ISO 8601 in the value attribute whatever the
    display locale. Formatting with the Swedish locale produced a value the
    browser silently rejected, so editing an event showed an empty date.
    """
    event_time = single_event.times.first()
    html = str(EventTimeForm(instance=event_time)["start"])

    date_value = re.search(r'type="date"[^>]*value="([^"]*)"', html).group(1)
    time_value = re.search(r'type="time"[^>]*value="([^"]*)"', html).group(1)

    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_value), date_value
    assert re.fullmatch(r"\d{2}:\d{2}", time_value), time_value


@pytest.mark.django_db
def test_time_field_has_a_sane_step(default_sphere, single_event):
    html = str(EventTimeForm(instance=single_event.times.first())["start"])
    assert 'step="300"' in html, "five-minute granularity keeps the spinner usable"


# --- round trip -------------------------------------------------------------


def _post_data_from(html):
    """Scrape a rendered form back into something postable."""
    data = {}
    for tag in re.findall(r"<input[^>]*>", html):
        name = re.search(r'name="([^"]+)"', tag)
        if not name:
            continue
        kind = re.search(r'type="([^"]+)"', tag)
        kind = kind.group(1) if kind else "text"
        value = re.search(r'value="([^"]*)"', tag)
        if kind in ("checkbox", "radio"):
            if "checked" in tag:
                data.setdefault(name.group(1), []).append(
                    value.group(1) if value else "on"
                )
        elif kind != "submit":
            data[name.group(1)] = value.group(1) if value else ""
    for match in re.finditer(
        r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', html, re.S
    ):
        chosen = ""
        # Attribute order is not fixed: Django renders `value="2" selected`,
        # so a regex expecting `selected` first silently reads every select as
        # empty — which looks exactly like the app dropping the field.
        for option in re.findall(r"<option[^>]*>", match.group(2)):
            if "selected" in option:
                value = re.search(r'value="([^"]*)"', option)
                chosen = value.group(1) if value else ""
                break
        data[match.group(1)] = chosen
    for match in re.finditer(
        r'<textarea[^>]*name="([^"]+)"[^>]*>(.*?)</textarea>', html, re.S
    ):
        data[match.group(1)] = match.group(2)
    return data


@pytest.mark.django_db
def test_loading_and_resaving_an_event_changes_nothing(
    client, default_sphere, event_factory, single_user, group, categories
):
    """
    The regression that matters most: EventForm.save() does
    tags.set(..., clear=True), so a form that renders its fields wrongly will
    silently strip an event's category on an untouched save.
    """
    event = event_factory(
        name="Bymarknad",
        days=5,
        category="loppis",
        host=group,
        owner_user=single_user,
    )
    client.force_login(single_user)
    url = reverse("calendar:event_update", kwargs={"pk": event.pk})

    data = _post_data_from(client.get(url).content.decode())
    response = client.post(url, data)

    assert response.status_code == 302, "an untouched form must validate"
    event.refresh_from_db()
    assert [t.slug for t in event.tags.all()] == ["loppis"], "category was stripped"
    assert event.host == group
    assert event.times.count() == 1
    assert event.name == "Bymarknad"


@pytest.mark.django_db
def test_changing_the_category_sticks(
    client, default_sphere, event_factory, single_user, categories
):
    event = event_factory(
        name="Byter kategori", days=5, category="loppis", owner_user=single_user
    )
    client.force_login(single_user)
    url = reverse("calendar:event_update", kwargs={"pk": event.pk})

    data = _post_data_from(client.get(url).content.decode())
    data["tags"] = ["Möten"]
    client.post(url, data)

    event.refresh_from_db()
    assert [t.slug for t in event.tags.all()] == ["moten"]


@pytest.mark.django_db
def test_a_new_event_can_be_given_a_category(
    client, default_sphere, single_user, categories
):
    """Before the fix this was impossible: the field rendered empty."""
    client.force_login(single_user)
    url = reverse("calendar:event_create")

    data = _post_data_from(client.get(url).content.decode())
    data.update(
        {
            "name": "Alldeles ny",
            "location_choice": str(EventForm.LOCATION_NEW),
            "venue_name": "Bygdegården",
            "host_choice": str(EventForm.HOST_NONE),
            "tags": ["Loppis"],
            "times-0-start_0": "2030-06-01",
            "times-0-start_1": "18:00",
            "times-0-end_0": "2030-06-01",
            "times-0-end_1": "20:00",
        }
    )
    response = client.post(url, data)

    assert response.status_code == 302, (
        response.context["form"].errors if response.context else None
    )
    from tollered.apps.calendar.models import Event

    event = Event.objects.get(name="Alldeles ny")
    assert [t.slug for t in event.tags.all()] == ["loppis"]
    assert EventTime.objects.filter(event=event).count() == 1


# --- duplicate groups and locations -----------------------------------------
#
# Both "new group" and "new location" were free text handed straight to
# objects.create(), with no check for a name already in use. Production ended
# up with "Tollereds byalag" and "Tollereds Byalag" as two groups, the same
# people's events split between them.
#
# The two halves do not get the same treatment, because their permission
# models differ. The "existing group" dropdown is deliberately limited to
# groups you belong to, so quietly attaching an event to a matched group would
# be a way around that; a name belonging to someone else's group is refused
# instead. Venues are already offered to everyone in their dropdown, so
# reusing one grants nothing -- but the person typing the name does not become
# a member, or retyping a venue's name would hand them edit rights over it.


def _new_event_data(sphere, **over):
    data = {
        "name": "Testhändelse",
        "description": "x",
        "origin_sphere": str(sphere.pk),
        "spheres": [str(sphere.pk)],
        "host_choice": str(EventForm.HOST_NONE),
        "location_choice": str(EventForm.LOCATION_ONLINE_ONLY),
    }
    data.update(over)
    return data


@pytest.mark.django_db
def test_new_group_name_belonging_to_someone_else_is_refused(
    default_sphere, group, single_user, other_user
):
    """other_user is not in `group`, so they may not claim its name."""
    form = EventForm(
        data=_new_event_data(
            default_sphere,
            host_choice=str(EventForm.HOST_NEW),
            new_host=group.name.upper(),
        ),
        user=other_user,
    )
    form.is_valid()
    assert "new_host" in form.errors


@pytest.mark.django_db
def test_member_retyping_their_own_group_name_reuses_it(
    default_sphere, group, single_user
):
    from tollered.apps.users.models import Group

    before = Group.objects.count()
    form = EventForm(
        data=_new_event_data(
            default_sphere,
            host_choice=str(EventForm.HOST_NEW),
            new_host=group.name.lower(),
        ),
        user=single_user,
    )
    assert form.is_valid(), form.errors
    event = form.save(commit=False)
    assert event.host_id == group.pk
    assert Group.objects.count() == before


@pytest.mark.django_db
def test_name_matching_folds_swedish_letters(default_sphere, single_user):
    """
    Regression: the first version of this used __iexact, and SQLite folds
    only ASCII, so "BYGDEGÅRDEN" did not match "Bygdegården" -- useless in a
    village where most names carry å, ä or ö.
    """
    from tollered.apps.users.models import Group

    mine = Group.objects.create(name="Nääs kammarmusikförening")
    mine.members.add(single_user)
    before = Group.objects.count()

    form = EventForm(
        data=_new_event_data(
            default_sphere,
            host_choice=str(EventForm.HOST_NEW),
            new_host="NÄÄS KAMMARMUSIKFÖRENING",
        ),
        user=single_user,
    )
    assert form.is_valid(), form.errors
    event = form.save(commit=False)
    assert event.host_id == mine.pk
    assert Group.objects.count() == before


@pytest.mark.django_db
def test_a_genuinely_new_group_name_is_still_created(
    default_sphere, group, single_user
):
    form = EventForm(
        data=_new_event_data(
            default_sphere,
            host_choice=str(EventForm.HOST_NEW),
            new_host="Helt ny förening",
        ),
        user=single_user,
    )
    assert form.is_valid(), form.errors
    event = form.save(commit=False)
    assert event.host.name == "Helt ny förening"
    assert event.host.pk != group.pk


@pytest.mark.django_db
def test_matching_venue_name_reuses_it_without_granting_membership(
    default_sphere, single_user, other_user
):
    from tollered.apps.users.models import Location

    venue = Location.objects.create(name="Bygdegården")
    venue.members.add(other_user)
    before = Location.objects.count()

    form = EventForm(
        data=_new_event_data(
            default_sphere,
            location_choice=str(EventForm.LOCATION_NEW),
            venue_name="BYGDEGÅRDEN",
            location_new="on",
            street="",
            zip_code="",
            city="",
        ),
        user=single_user,
    )
    assert form.is_valid(), form.errors
    event = form.save(commit=False)

    assert event.location_id == venue.pk
    assert Location.objects.count() == before
    assert not venue.members.filter(pk=single_user.pk).exists()
