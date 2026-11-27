"""
Sitemaps for Google and friends.

Added 2026-11-27, answering the client's "kan man googleoptimere på en eller
anden måde?" from the meeting on 2026-11-20. A sitemap does not improve
ranking by itself; it tells a crawler which URLs exist and when they last
changed, which matters here because most event pages are reachable only
through a dated listing that scrolls past them.
"""
from datetime import timedelta

from django.contrib.sitemaps import Sitemap
from django.db.models import Q
from django.utils import timezone
from django.urls import reverse

from .models import Event


class EventSitemap(Sitemap):
    """Every event a reader is allowed to see."""

    changefreq = "weekly"
    priority = 0.7
    protocol = "https"
    limit = 2000

    def items(self):
        # Must mirror EventDetailView.get_queryset() exactly, or the sitemap
        # advertises URLs that 404.
        #
        # active() alone (published + not deleted + not unlisted) is NOT the
        # visible set: the detail view also drops anything whose last time is
        # more than max_days_lookback days old, so an old event 404s for an
        # anonymous reader even though it is still published. Listing those
        # put 13 of 25 URLs in this sitemap on a dead link the first time
        # round -- worse for ranking than having no sitemap at all.
        #
        # The window is read off the view rather than copied, so the two
        # cannot drift apart.
        from .views import EventDetailView

        cutoff = timezone.now() - timedelta(days=EventDetailView.max_days_lookback)
        return (
            Event.objects.active()
            .filter(Q(times__start__gte=cutoff) | Q(times__end__gte=cutoff))
            .distinct()
            .order_by("-id")
        )

    def lastmod(self, obj):
        return obj.modified

    def location(self, obj):
        return obj.get_absolute_url()


class StaticViewSitemap(Sitemap):
    """The handful of pages that are not an event."""

    changefreq = "daily"
    priority = 0.5
    protocol = "https"

    def items(self):
        return [
            ("calendar:index", 1.0),
            ("calendar:group_list", 0.5),
            ("calendar:location_list", 0.5),
            ("news:about", 0.4),
            ("news:about_manual", 0.5),
            ("news:about_manual_groups", 0.4),
            ("news:about_guidelines", 0.4),
            ("news:about_tips", 0.3),
            ("news:about_details", 0.3),
            ("news:about_terms", 0.3),
            ("news:about_cookies", 0.2),
        ]

    def priority(self, item):  # noqa: F811 - overrides the class attribute
        return item[1]

    def location(self, item):
        return reverse(item[0])


sitemaps = {
    "static": StaticViewSitemap,
    "events": EventSitemap,
}
