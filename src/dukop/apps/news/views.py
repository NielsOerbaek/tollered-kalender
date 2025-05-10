from django.contrib.auth.views import RedirectURLMixin
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.generic import TemplateView
from django.views.generic.base import RedirectView
from django.views.generic.detail import DetailView

from . import models


class NewsStoryView(DetailView):
    template_name = "news/story.html"
    model = models.NewsStory
    queryset = models.NewsStory.objects.filter(published=True)

    context_object_name = "story"

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        if self.request.htmx:
            c["base_template_name"] = "base_partial.html"
        else:
            c["base_template_name"] = "base.html"
        return c


class NewsTemplateView(TemplateView):
    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        if self.request.htmx:
            c["base_template_name"] = "base_partial.html"
        else:
            c["base_template_name"] = "base.html"
        return c


class NewsDismissBanner(RedirectView, RedirectURLMixin):
    def get_redirect_url(self, *args, **kwargs):
        news = get_object_or_404(
            models.NewsStory.objects.filter(published=True), pk=kwargs.get("pk")
        )
        next_url = self.request.GET.get("next")
        self.request.session["banner_news_dismissed"] = (
            self.request.session.get("banner_news_dismissed", "") + str(news.id) + ";"
        )
        if next_url:
            url_is_safe = url_has_allowed_host_and_scheme(
                url=next_url,
                allowed_hosts=self.get_success_url_allowed_hosts(),
                require_https=self.request.is_secure(),
            )
            if url_is_safe:
                return next_url
        redirect("calendar:index")
