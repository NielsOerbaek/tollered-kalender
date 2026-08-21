from django.apps import AppConfig


class CalendarConfig(AppConfig):
    name = "tollered.apps.calendar"
    label = "calendar"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from . import signals  # noqa
