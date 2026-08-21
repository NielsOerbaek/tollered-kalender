from django.shortcuts import render
from ratelimit.exceptions import Ratelimited


def handler403(request, exception=None):
    """
    Rate-limited requests arrive here because django-ratelimit's Ratelimited is
    a PermissionDenied subclass. Upstream answered both cases with a bare
    plain-text line; on a village calendar where a whole household shares one
    IP, that reads as "the site is broken". Both now render a real page.
    """
    if isinstance(exception, Ratelimited):
        return render(request, "429.html", {}, status=429)
    return render(request, "403.html", {}, status=403)


def handler404(request, exception):
    return render(request, "404.html", {}, status=404)


def handler500(request, exception=None):
    return render(request, "500.html", {}, status=500)
