from django.urls import path

from . import views


app_name = "news"

urlpatterns = [
    path(
        "about/",
        views.NewsTemplateView.as_view(template_name="news/about/index.html"),
        name="about",
    ),
    path(
        "about/guidelines/",
        views.NewsTemplateView.as_view(template_name="news/about/guidelines.html"),
        name="about_guidelines",
    ),
    path(
        "about/tips/",
        views.NewsTemplateView.as_view(template_name="news/about/tips.html"),
        name="about_tips",
    ),
    path(
        "about/details/",
        views.NewsTemplateView.as_view(template_name="news/about/details.html"),
        name="about_details",
    ),
    path(
        "about/kakor/",
        views.NewsTemplateView.as_view(template_name="news/about/cookies.html"),
        name="about_cookies",
    ),
    # Two pages rather than one long one, so each sits the same size as the
    # other about-pages and the pill row stays the way around them.
    path(
        "about/handbok/",
        views.NewsTemplateView.as_view(template_name="news/about/manual.html"),
        name="about_manual",
    ),
    path(
        "about/handbok/grupper/",
        views.NewsTemplateView.as_view(
            template_name="news/about/manual_groups.html"
        ),
        name="about_manual_groups",
    ),
    # Wording supplied by the client 2026-11-20, published 2026-11-27. Sits
    # beside about/guidelines/, which states the same house rules in plain
    # Swedish; this is the formal half.
    path(
        "about/villkor/",
        views.NewsTemplateView.as_view(template_name="news/about/terms.html"),
        name="about_terms",
    ),
    path("dismiss/<int:pk>/", views.NewsDismissBanner.as_view(), name="dismiss_banner"),
    path("<int:pk>/", views.NewsStoryView.as_view(), name="story"),
]
