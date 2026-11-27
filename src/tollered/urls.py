"""
URL configuration for Tollereds kalender.

The ``urlpatterns`` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/2.1/topics/http/urls/

Examples:
    Function views
        1. Add an import: from tollered.apps.my_app import views
        2. Add a URL to urlpatterns: path("", views.home, name="home")
    Class-based views
        1. Add an import: from tollered.apps.other_app.views import Home
        2. Add a URL to urlpatterns: path("", Home.as_view(), name="home")
    Including another URLconf
        1. Import the include() function: from django.urls import include, path
        2. Add a URL to urlpatterns: path("blog/", include("tollered.apps.blog.urls"))

"""

from django.conf import settings
from django.conf.urls.i18n import i18n_patterns
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.urls import include
from django.urls import path
from django.views.generic import TemplateView
from tollered.admin_login import admin_login
from tollered.apps.api.views import api
from tollered.apps.calendar import views as calendar_views
from tollered.apps.calendar.sitemaps import sitemaps
from tollered.apps.sync_old.views import RedirectOld

urlpatterns = [
    path(
        "<int:pk>/",
        calendar_views.EventDetailShortLink.as_view(),
        name="event_detail_short",
    ),
    path("events/<int:pk>", RedirectOld.as_view()),
    path("api/v1/", api.urls),
    # Must precede the admin include below: Django takes the first match, and
    # this replaces the admin's own password form with the site's email-code
    # login. See tollered/admin_login.py for why.
    path("admin/login/", admin_login, name="admin_login"),
    # Outside i18n_patterns on purpose: a crawler asks for exactly /robots.txt
    # and /sitemap.xml, and prefix_default_language=False would still leave
    # these inside the localised block, where a future second language would
    # move them.
    path(
        "robots.txt",
        TemplateView.as_view(
            template_name="robots.txt", content_type="text/plain; charset=utf-8"
        ),
        name="robots_txt",
    ),
    path(
        "sitemap.xml",
        sitemap,
        {"sitemaps": sitemaps},
        name="django.contrib.sitemaps.views.sitemap",
    ),
] + i18n_patterns(
    path("admin/", admin.site.urls),
    path("news/", include("tollered.apps.news.urls")),
    path("users/", include("tollered.apps.users.urls")),
    path("", include("tollered.apps.calendar.urls")),
    # Single-language site, so there is no reason to push everything under
    # /sv/. Reversing and LocaleMiddleware both still work.
    prefix_default_language=False,
)

if settings.DEBUG:
    import debug_toolbar

    urlpatterns = (
        [path("__debug__/", include(debug_toolbar.urls))]
        + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
        + urlpatterns
    )


handler403 = "tollered.views.handler403"
handler404 = "tollered.views.handler404"
handler500 = "tollered.views.handler500"
