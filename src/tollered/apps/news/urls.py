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
    path("dismiss/<int:pk>/", views.NewsDismissBanner.as_view(), name="dismiss_banner"),
    path("<int:pk>/", views.NewsStoryView.as_view(), name="story"),
]
