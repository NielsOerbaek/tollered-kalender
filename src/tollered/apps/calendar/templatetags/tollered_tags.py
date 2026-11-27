"""
Template tags added by the Tollered fork.

These back the "1A" front page: a day-grouped list of the rest of the current
week, a compact list of what comes later in the month, and a month grid.

Kept separate from ``calendar_tags`` so that merges from upstream django-dukop
stay easy.
"""

import calendar as pycalendar
import json
from datetime import date as date_cls
from datetime import datetime
from datetime import time as time_cls
from datetime import timedelta
from datetime import timezone as dt_timezone
from urllib.parse import urlencode

from django import template
from django.utils.safestring import mark_safe
from django.conf import settings
from django.db.models import Q
from django.urls import NoReverseMatch
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.html import strip_tags
from django.utils.text import Truncator

import markdown

from .. import models
from ..utils import get_now

register = template.Library()


# Categories are configured rather than hard-coded, so a village can rename
# them without touching templates. Slugs must match the taggit slugs and the
# $categories map in _tokens.scss.
DEFAULT_CATEGORIES = [
    ("moten", "Möten"),
    ("musik-kultur", "Musik & kultur"),
    ("idrott-friluft", "Idrott & friluft"),
    ("barn-familj", "Barn & familj"),
    ("arbetsdag", "Arbetsdag"),
    ("loppis", "Loppis"),
]


def get_categories():
    return getattr(settings, "TOLLERED_CATEGORIES", DEFAULT_CATEGORIES)


def _known_slugs():
    return {slug for slug, _name in get_categories()}


def _aware(d, t):
    """Combine a date and a time into a timezone-aware datetime."""
    return timezone.make_aware(datetime.combine(d, t))


def _day_start(d):
    return _aware(d, time_cls.min)


def _day_end(d):
    return _aware(d, time_cls.max)


def _base_queryset(context, sphere=None, tag=None):
    """
    All EventTime rows the current visitor is allowed to see, optionally
    narrowed to a sphere and a category tag.
    """
    user = context.get("user")
    if user and user.is_authenticated:
        qs = models.EventTime.objects.active(unlisted_except_owner=user)
    else:
        qs = models.EventTime.objects.active()

    if sphere:
        qs = qs.filter(
            Q(event__spheres=sphere)
            | Q(event__spheres__metaspheres=sphere, event__spheres__hidden=False)
        )

    if tag:
        qs = qs.filter(event__tags__slug=tag)

    # Child events are shown inside their parent's programme, not on their own.
    qs = qs.filter(Q(event__parent_event=None) | Q(event__featured=True))

    return (
        qs.select_related("event", "event__location", "event__host")
        .prefetch_related("event__tags")
        .distinct()
    )


def _in_range(qs, start_date, end_date):
    """EventTimes that start within [start_date, end_date] (inclusive, local)."""
    return qs.filter(
        start__gte=_day_start(start_date), start__lte=_day_end(end_date)
    ).order_by("start")


def _dedupe_by_event(event_times):
    """
    An event with many occurrences would otherwise dominate a listing. Keep the
    first occurrence per event *per day*, which is what a day-grouped list wants.
    """
    seen = set()
    out = []
    for et in event_times:
        key = (et.event_id, timezone.localtime(et.start).date())
        if key in seen:
            continue
        seen.add(key)
        out.append(et)
    return out


# ---------------------------------------------------------------------------
# Week view
# ---------------------------------------------------------------------------


@register.simple_tag(takes_context=True)
def week_days(context, sphere=None, tag=None, week_offset=0):
    """
    The remainder of the current week, grouped by day.

    Offsetting by a week shows that whole week (Monday–Sunday) instead. Days
    with no events are dropped — an empty Tuesday is noise, not information.
    """
    week_offset = int(week_offset or 0)
    today = get_now().date()

    if week_offset == 0:
        first = today
    else:
        first = today - timedelta(days=today.weekday()) + timedelta(weeks=week_offset)

    # Sunday of the week that `first` belongs to.
    last = first + timedelta(days=6 - first.weekday())

    qs = _in_range(_base_queryset(context, sphere, tag), first, last)
    event_times = _dedupe_by_event(qs)

    by_day = {}
    for et in event_times:
        by_day.setdefault(timezone.localtime(et.start).date(), []).append(et)

    days = []
    for offset in range((last - first).days + 1):
        d = first + timedelta(days=offset)
        if d not in by_day:
            continue
        days.append(
            {
                "date": d,
                "day_number": d.day,
                "weekday": date_format(d, format="l"),
                "month_short": date_format(d, format="N"),
                "events": by_day[d],
            }
        )

    return {
        "first": first,
        "last": last,
        "days": days,
        "count": len(event_times),
        "week_offset": week_offset,
    }


@register.simple_tag
def week_range_label(week):
    """'Torsdag 20 – söndag 23 augusti', collapsing the month when it repeats."""
    first, last = week["first"], week["last"]
    if first == last:
        return "{} {} {}".format(
            date_format(first, format="l").capitalize(),
            first.day,
            date_format(first, format="F"),
        )
    if first.month == last.month:
        return "{} {} – {} {} {}".format(
            date_format(first, format="l").capitalize(),
            first.day,
            date_format(last, format="l"),
            last.day,
            date_format(last, format="F"),
        )
    return "{} {} {} – {} {} {}".format(
        date_format(first, format="l").capitalize(),
        first.day,
        date_format(first, format="F"),
        date_format(last, format="l"),
        last.day,
        date_format(last, format="F"),
    )


# ---------------------------------------------------------------------------
# "Later this month"
# ---------------------------------------------------------------------------


@register.simple_tag(takes_context=True)
def later_this_month(context, week, sphere=None, tag=None, max_count=6):
    """
    What follows the current week, up to the end of the month. Falls forward
    into the next month when the current one is nearly over, so the section is
    not left empty at month's end.
    """
    start = week["last"] + timedelta(days=1)
    _first_weekday, days_in_month = pycalendar.monthrange(start.year, start.month)
    end = date_cls(start.year, start.month, days_in_month)

    # Less than a week left in the month? Look a full month ahead instead.
    if (end - start).days < 7:
        end = start + timedelta(days=31)

    qs = _in_range(_base_queryset(context, sphere, tag), start, end)
    return {
        "start": start,
        "end": end,
        "label": date_format(start, format="F").upper(),
        "events": _dedupe_by_event(qs)[: int(max_count)],
    }


# ---------------------------------------------------------------------------
# Month view
# ---------------------------------------------------------------------------


@register.simple_tag(takes_context=True)
def month_grid(context, sphere=None, tag=None, month_offset=0, max_per_day=3):
    """
    A Monday-first month matrix. Each cell carries its date, whether it belongs
    to the displayed month, whether it is today or already behind us, and the
    events starting that day.
    """
    month_offset = int(month_offset or 0)
    today = get_now().date()

    # Walk whole months so day-of-month never overflows.
    year, month = today.year, today.month + month_offset
    year += (month - 1) // 12
    month = (month - 1) % 12 + 1
    anchor = date_cls(year, month, 1)

    cal = pycalendar.Calendar(firstweekday=0)  # Monday
    weeks = cal.monthdatescalendar(anchor.year, anchor.month)
    first, last = weeks[0][0], weeks[-1][-1]

    qs = _in_range(_base_queryset(context, sphere, tag), first, last)

    by_day = {}
    for et in _dedupe_by_event(qs):
        by_day.setdefault(timezone.localtime(et.start).date(), []).append(et)

    grid = []
    for week in weeks:
        row = []
        for d in week:
            events = by_day.get(d, [])
            row.append(
                {
                    "date": d,
                    "day": d.day,
                    "outside": d.month != anchor.month,
                    "today": d == today,
                    "past": d < today,
                    "events": events[: int(max_per_day)],
                    "more": max(0, len(events) - int(max_per_day)),
                }
            )
        grid.append(row)

    return {
        "anchor": anchor,
        "label": "{} {}".format(
            date_format(anchor, format="F").capitalize(), anchor.year
        ),
        "prev_label": date_format(
            (anchor - timedelta(days=1)).replace(day=1), format="F"
        ).capitalize(),
        "next_label": date_format(
            (anchor + timedelta(days=32)).replace(day=1), format="F"
        ).capitalize(),
        "prev_offset": month_offset - 1,
        "next_offset": month_offset + 1,
        "weeks": grid,
        # 1 Jan 2024 was a Monday. Trimmed to three characters because Swedish
        # abbreviates Thursday as "tors", which makes that column wider than
        # the rest.
        "weekday_names": [
            date_format(date_cls(2024, 1, 1) + timedelta(days=i), format="D").upper()[
                :3
            ]
            for i in range(7)
        ],
    }


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------


@register.simple_tag
def event_category(event):
    """
    The badge for an event: its first tag that maps to a configured category,
    otherwise its first tag, otherwise nothing.

    Returns a dict so templates can do ``{{ cat.slug }}`` / ``{{ cat.name }}``.
    """
    known = _known_slugs()
    tags = list(event.tags.all())
    if not tags:
        return None
    for tag in tags:
        if tag.slug in known:
            return {"slug": tag.slug, "name": tag.name, "css": tag.slug}
    return {"slug": tags[0].slug, "name": tags[0].name, "css": "default"}


# ---------------------------------------------------------------------------
# "Add to calendar" shortcuts
# ---------------------------------------------------------------------------

# Google and Yahoo take UTC in iCalendar basic format; the Outlook deeplinks
# take ISO 8601. Apple has no web endpoint — it opens .ics natively, which is
# also the correct answer for Thunderbird and every other desktop client.
_GOOGLE = "https://calendar.google.com/calendar/render"
_OUTLOOK_LIVE = "https://outlook.live.com/calendar/0/deeplink/compose"
_OUTLOOK_365 = "https://outlook.office.com/calendar/0/deeplink/compose"
_YAHOO = "https://calendar.yahoo.com/"


def _utc_basic(dt):
    return dt.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _iso(dt):
    return dt.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@register.simple_tag(takes_context=True)
def add_to_calendar_links(context, event, event_time=None):
    """
    Build "add to calendar" URLs for one occurrence of an event.

    Returns a list of dicts: {name, url, icon, download}. `icon` is a class
    suffix matching the $icons map in _icons.scss.
    """
    occurrence = event_time or event.times.future().first() or event.times.first()
    if not occurrence or not occurrence.start:
        return []

    start = timezone.localtime(occurrence.start)
    end = timezone.localtime(occurrence.end) if occurrence.end else None
    if not end:
        # No end time recorded. Two hours is the least-surprising default —
        # better than a zero-length entry, which some clients drop entirely.
        end = start + timedelta(hours=2)

    request = context.get("request")
    location = event.get_display_venue() or ""

    details = event_blurb(event, 400)
    if request:
        try:
            event_url = request.build_absolute_uri(
                reverse(
                    "calendar:event_detail",
                    kwargs={"pk": event.pk, "slug": event.slug},
                )
            )
            details = (details + "\n\n" + event_url).strip()
        except NoReverseMatch:
            pass

    google = "{}?{}".format(
        _GOOGLE,
        urlencode(
            {
                "action": "TEMPLATE",
                "text": event.name,
                "dates": "{}/{}".format(_utc_basic(start), _utc_basic(end)),
                "details": details,
                "location": location,
            }
        ),
    )

    def outlook(base):
        return "{}?{}".format(
            base,
            urlencode(
                {
                    "path": "/calendar/action/compose",
                    "rru": "addevent",
                    "subject": event.name,
                    "startdt": _iso(start),
                    "enddt": _iso(end),
                    "body": details,
                    "location": location,
                }
            ),
        )

    yahoo = "{}?{}".format(
        _YAHOO,
        urlencode(
            {
                "v": "60",
                "view": "d",
                "type": "20",
                "title": event.name,
                "st": _utc_basic(start),
                "et": _utc_basic(end),
                "desc": details,
                "in_loc": location,
            }
        ),
    )

    links = [
        {"name": "Google", "url": google, "icon": "google", "download": False},
        {
            "name": "Outlook",
            "url": outlook(_OUTLOOK_LIVE),
            "icon": "windows",
            "download": False,
        },
        {
            "name": "Office 365",
            "url": outlook(_OUTLOOK_365),
            "icon": "windows",
            "download": False,
        },
        {"name": "Yahoo", "url": yahoo, "icon": "calendar", "download": False},
    ]

    try:
        ics = reverse("calendar:feed_event_ical", kwargs={"event_id": event.id})
        # Apple Calendar, Thunderbird and the phone defaults all consume .ics.
        links.insert(
            1, {"name": "Apple", "url": ics, "icon": "apple", "download": True}
        )
        links.append(
            {
                "name": "Ladda ner (.ics)",
                "url": ics,
                "icon": "download",
                "download": True,
            }
        )
    except NoReverseMatch:
        pass

    return links


@register.filter
def event_blurb(event, length=180):
    """
    A plain-text teaser for a list row.

    Upstream's ``event_description`` wraps its result in <p> tags, which cannot
    be nested inside the paragraph the design puts it in — and the source is
    Markdown, so the raw text would leak ``**`` and ``[]()`` into the listing.
    """
    source = event.description or event.short_description or ""
    if not source:
        return ""
    rendered = markdown.markdown(source, extensions=["extra"])
    text = strip_tags(rendered).replace("&nbsp;", " ")
    text = " ".join(text.split())
    return Truncator(text).chars(int(length))


# ---------------------------------------------------------------------------
# Recurrences
# ---------------------------------------------------------------------------


@register.simple_tag
def recurrence_label(recurrence):
    """
    'Varje torsdag', 'Varannan tisdag', 'Tredje torsdagen i månaden'.

    Upstream's ``recurrence_interval`` builds this from gettext strings that
    have no Swedish catalogue yet, so the fork phrases it directly. Takes the
    values() dict that IndexView puts in the context.
    """
    start = recurrence.get("next__start")
    weekday = date_format(timezone.localtime(start), format="l") if start else "veckan"

    if recurrence.get("every_week"):
        return "Varje {}".format(weekday)
    if recurrence.get("biweekly_even") or recurrence.get("biweekly_odd"):
        return "Varannan {}".format(weekday)
    if recurrence.get("first_week_of_month"):
        return "Första {}en i månaden".format(weekday)
    if recurrence.get("second_week_of_month"):
        return "Andra {}en i månaden".format(weekday)
    if recurrence.get("third_week_of_month"):
        return "Tredje {}en i månaden".format(weekday)
    if recurrence.get("last_week_of_month"):
        return "Sista {}en i månaden".format(weekday)
    return "Återkommande"


@register.simple_tag
def category_list(active=None):
    """The filter chips, with the active one marked."""
    return [
        {"slug": slug, "name": name, "active": slug == active}
        for slug, name in get_categories()
    ]


@register.filter
def json_script_value(value):
    """
    Render ``value`` as a JSON string literal, safe to drop inside a <script>.

    For the schema.org/Event block on the event detail page. Everything that
    goes through here -- an event's name, its description, a venue name, a
    street -- is typed by a villager, so this is an injection boundary, not
    formatting.

    ``json.dumps`` alone is not enough. It escapes quotes and newlines but
    leaves ``<`` and ``>`` as they are, and an HTML parser ends a <script>
    element at the first ``</script`` it sees regardless of JSON quoting: a
    description containing ``</script><img src=x onerror=...>`` would break
    out of the block entirely. Escaping ``<``, ``>`` and ``&`` to their \\u
    forms keeps the value a valid JSON string while making that impossible.
    U+2028/U+2029 are escaped too -- legal in JSON, fatal in JavaScript.

    This is the same escape set Django's own ``json_script`` applies; it is
    not reused directly because that one emits a whole wrapping <script> tag
    with an id, and here the value sits inside a larger hand-written object.
    """
    text = "" if value is None else str(value)
    return mark_safe(  # noqa: S308 - every unsafe character is escaped below
        json.dumps(text, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
