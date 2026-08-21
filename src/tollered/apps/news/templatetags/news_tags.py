from django import template
from django.utils import translation

from .. import models

register = template.Library()


@register.simple_tag(takes_context=True)
def get_short_news(context, max_count=3):
    request = context.get("request")
    return (
        models.NewsStory.objects.filter(
            published=True, language_code=request.LANGUAGE_CODE
        )
        .exclude(short_story="")
        .order_by("-created")[: int(max_count)]
    )


@register.simple_tag(takes_context=True)
def get_news_banner(context, max_count=3):
    request = context["request"]
    used_ids = request.session.get("banner_news_dismissed", "").split(";")
    used_ids = filter(lambda x: bool(x), used_ids)
    language_code = translation.get_language()
    return (
        models.NewsStory.objects.filter(
            published=True,
            display_as_banner=True,
            language_code=language_code,
        )
        .exclude(id__in=used_ids)
        .order_by("-created")[: int(max_count)]
    )
