from django.contrib import admin

from . import models


class NewsImageInline(admin.TabularInline):
    model = models.NewsImage


@admin.register(models.NewsStory)
class NewsStoryAdmin(admin.ModelAdmin):
    list_display = ("headline", "created", "short_story")
    inlines = [NewsImageInline]
