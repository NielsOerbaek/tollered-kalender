from django.urls import path
from django.views.generic import TemplateView

from . import views


app_name = "news"

urlpatterns = [
    path(
        "about/",
        TemplateView.as_view(template_name="news/about/index.html"),
        name="about",
    ),
    path(
        "about/guidelines/",
        TemplateView.as_view(template_name="news/about/guidelines.html"),
        name="about_guidelines",
    ),
    path(
        "about/tips/",
        TemplateView.as_view(template_name="news/about/tips.html"),
        name="about_tips",
    ),
    path(
        "about/details/",
        TemplateView.as_view(template_name="news/about/details.html"),
        name="about_details",
    ),
    path("dismiss/<int:pk>/", views.NewsDismissBanner.as_view(), name="dismiss_banner"),
    path("<int:pk>/", views.NewsStoryView.as_view(), name="story"),
]
