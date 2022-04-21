from django.urls import path

from . import views


app_name = "news"

urlpatterns = [
    path("about/", views.AboutView.as_view(), name="about"),
    path("dismiss/<int:pk>/", views.NewsDismissBanner.as_view(), name="dismiss_banner"),
    path("<int:pk>/", views.NewsStoryView.as_view(), name="story"),
]
