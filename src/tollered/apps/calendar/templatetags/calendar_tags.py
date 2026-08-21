from datetime import timedelta

from django import template
from django.contrib.sites.models import Site
from django.db.models import Q
from django.db.models.aggregates import Count
from django.template.base import Node
from django.template.defaultfilters import truncatechars
from django.urls.base import reverse
from django.utils import timezone
from django.utils.functional import keep_lazy
from django.utils.html import linebreaks
from django.utils.safestring import mark_safe
from django.utils.timezone import localtime
from django.utils.translation import gettext as _

import markdown

from .. import models
from .. import utils

register = template.Library()


@register.simple_tag(takes_context=True)
def get_event_times(  # noqa: max-complexity=12
    context,
    from_date=None,
    to_date=None,
    days=None,
    max_count=100,
    latest_first=False,
    featured=None,
    has_image=None,
    sphere=None,
    host=None,
    location=None,
    hide_recurring=False,
    hide_child_events=True,
    display_all_times=False,
    extra_lookup_to_avoid_duplicates=0,
    parent_event=None,
    tags=None,
):
    """
    :param display_all_times: will display other upcoming times inside the event, not just the single EventTime object that we are iterating over.
    """

    lookups = []

    if sphere:
        lookups.append(
            Q(
                Q(event__spheres=sphere)
                | Q(event__spheres__metaspheres=sphere, event__spheres__hidden=False)
            )
        )

    if from_date == "today_from_08":
        from_date = utils.get_now().replace(minute=0, hour=8, second=0)
        to_date = (from_date + timedelta(days=1)).replace(hour=0)
    elif from_date == "future":
        from_date = utils.get_now()
    else:
        from_date = utils.get_now().replace(minute=0, hour=0, second=0)

    if days and not to_date:
        to_date = from_date + timedelta(days=days)

    if from_date:
        lookups.append((Q(start__gte=from_date) & Q(end=None)) | Q(end__gte=from_date))

    if to_date:
        lookups.append(Q(start__lte=to_date))

    if featured is not None:
        if featured:
            lookups.append(Q(event__featured=True) | Q(event__not_featured=False))

    if host is not None:
        lookups.append(Q(event__host=host))

    if location is not None:
        lookups.append(Q(event__location=location))

    if hide_recurring:
        lookups.append(Q(recurrence=None))

    if hide_child_events:
        lookups.append(Q(event__parent_event=None) | Q(event__featured=True))

    if parent_event:
        lookups.append(Q(event__parent_event=parent_event))

    if has_image is not None:
        if has_image:
            lookups.append(Q(event__images__id__gte=0))
        else:
            lookups.append(Q(event__images=None))

    if tags is not None:
        lookups.append(Q(event__tags__in=tags))

    reorder_at_the_end = False
    if featured:
        order_by = ["-event__featured", "start__date", "end__date", "start", "end"]
        reorder_at_the_end = True
    elif latest_first:
        order_by = ["-event__id"]
        reorder_at_the_end = False
    else:
        order_by = ["start__date", "-end__date", "start", "end"]

    user = context.get("user")
    if user and user.is_authenticated:
        qs = models.EventTime.objects.active(unlisted_except_owner=user)
    else:
        qs = models.EventTime.objects.active()

    # Select double the amount of EventTime objects that we need, as we will
    # later trim this list.
    # TODO: Introduce a HAVING clause and filter out events with lots of
    # occurrences, such that they are only listed if they are "featured".
    final_qs = (
        qs.filter(*lookups)
        .select_related("event", "recurrence")
        .prefetch_related(
            "event__images",
            "event__links",
            "event__child_events",
            "event__parent_event",
        )
        .order_by(*order_by)
    ).distinct()[: (max_count + extra_lookup_to_avoid_duplicates)]

    # We need the result as a list, as it will be iterated many times in different
    # locations - and it needs to be re-sorted
    final_list = list(final_qs)

    if reorder_at_the_end:
        # We cannot compare NoneType with datetime.datetime
        compare_to_if_none = timezone.now() + timedelta(days=365)
        # Sorts the list in-place
        final_list.sort(
            key=lambda x: (x.start or compare_to_if_none, x.end or compare_to_if_none)
        )

    # This will make us remove events that are listed several times. As we are
    # iterating over EventTime and not Event, we will have to trim the list
    # again.
    final_list_without_duplicate_events = []
    if not display_all_times:
        seen_events = set()
        for item in final_list:
            if item.event.id not in seen_events:
                final_list_without_duplicate_events.append(item)
            seen_events.add(item.event.id)
    else:
        final_list_without_duplicate_events = final_list

    # Trim the list again
    final_list = final_list_without_duplicate_events[:max_count]

    return final_list


@register.simple_tag
def event_timeline_properties(event_time, now=None):
    """
    Properties to be used by the timeline filter
    """

    if not now:
        now = localtime(utils.get_now())

    hours_x_min = 8
    hours_x_max = 24
    hours_x = hours_x_max - hours_x_min

    start = localtime(event_time.start)
    end = localtime(event_time.end) if event_time.end else None

    if start.date() < now.date() or start.hour < hours_x_min:
        x_start = hours_x_min
    else:
        x_start = start.hour + (start.minute / 60.0)

    if not end:
        x_end = x_start
    elif end.date() > now.date() or end.hour >= hours_x_max:
        x_end = hours_x_max
    else:
        x_end = end.hour + (end.minute / 60.0)

    x_start_pct = 100.0 * float(x_start - hours_x_min) / hours_x
    x_end_pct = 100.0 * float(x_end - hours_x_min) / hours_x

    width_pct = x_end_pct - x_start_pct

    return {
        "x_start_pct": x_start_pct,
        "x_end_pct": x_end_pct,
        "width_pct": width_pct,
    }


@register.simple_tag(takes_context=True)
def get_sphere_feature_tags(context, sphere):
    return (
        sphere.tagproperty_set.filter(enabled=True, locale=context["LANGUAGE_CODE"])
        .annotate(
            total_count=Count("tagged_items", filter=Q(tags__event__unlisted=False)),
            total_upcoming_count=Count(
                "tagged_items",
                filter=Q(
                    tags__event__unlisted=False,
                    tags__event__times__start__gte=timezone.now(),
                ),
            ),
        )
        .order_by("feature_headline")
    )


@register.filter_function
def tollered_date(dtm):
    return utils.display_date(dtm)


@register.filter_function
def tollered_time(dtm):
    return utils.display_time(dtm)


@register.filter_function
def tollered_datetime(dtm):
    return utils.display_datetime(dtm)


@register.filter_function
def tollered_interval(start, end=None):
    """
    Displays an interval, e.g. "2021-04-02 15:00-16:00"
    """
    return utils.display_interval(start, end, line_break=False)


@register.filter_function
def tollered_interval_linebreak(start, end=None):
    """
    Displays an interval, e.g. "2021-04-02 15:00<br> - 2021-04-03 16:00"
    """
    return mark_safe(utils.display_interval(start, end, line_break=True))


@register.simple_tag
def feed_link(feed_url, **kwargs):
    """
    Takes a resolvable view name and returns a full path, i.e. calendar:feed_rss
    """
    current_site = Site.objects.get_current()
    domain = current_site.domain
    return "https://{}{}".format(domain, reverse(feed_url, kwargs=kwargs))


@register.filter
def url_alias(url):
    """
    Turns for instance "https://mastodon.org/blah/blah" into "mastodon.org"
    """

    if not url:
        return "Invalid URL"

    try:
        __, domain_path = url.split("://")
        domain = domain_path.split("/")[0]
        if domain.startswith("www."):
            domain = domain[4:]
        if domain == "facebook.com":
            domain = "facebook.com (which tracks you)"
        return domain
    except (IndexError, ValueError):
        return "Invalid URL"


@register.filter
def event_can_edit(event, user):
    return event.can_edit(user)


@register.filter
def group_can_edit(group, user):
    return group.can_edit(user)


@register.filter
def location_can_edit(location, user):
    return location.members.filter(id=user.id).exists()


@register.filter
@mark_safe
def event_description(event, truncate=100):
    truncated_description = ""
    if event.description:
        truncated_description = truncatechars(event.description, truncate)
    else:
        truncated_description = truncatechars(event.short_description, truncate)

    return linebreaks(truncated_description)


@register.filter
def recurrence_interval(recurrence_like_obj):
    return models.EventRecurrence.recurrence_name_static(recurrence_like_obj)


@register.filter
def has_locations(user):
    return user.tollered_groups.all().exists()


@register.filter
def pluralize_weekday_name(weekday):
    """This is necessary to translate weekday names in plural. Otherwise, weekday names exist only in singular."""

    if weekday == _("Monday"):
        return _("Mondays")
    if weekday == _("Tuesday"):
        return _("Tuesdays")
    if weekday == _("Wednesday"):
        return _("Wednesdays")
    if weekday == _("Thursday"):
        return _("Thursdays")
    if weekday == _("Friday"):
        return _("Fridays")
    if weekday == _("Saturday"):
        return _("Saturdays")
    if weekday == _("Sunday"):
        return _("Sundays")


@register.tag
def linebreakless(parser, token):
    nodelist = parser.parse(("endlinebreakless",))
    parser.delete_first_token()
    return LinebreaklessNode(nodelist)


class LinebreaklessNode(Node):
    def __init__(self, nodelist):
        self.nodelist = nodelist

    def render(self, context):
        strip_line_breaks = keep_lazy(str)(lambda x: x.replace("\n", ""))
        return strip_line_breaks(self.nodelist.render(context).strip())


@register.filter
def markdownify(text):
    return mark_safe(
        markdown.markdown(
            text,
            extensions=[
                "pymdownx.magiclink",
                "pymdownx.saneheaders",
                "pymdownx.striphtml",
                "pymdownx.betterem",
            ],
        )
    )
