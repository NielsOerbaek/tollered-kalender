import datetime

from django.forms.utils import to_current_timezone
from django.forms.widgets import ClearableFileInput
from django.forms.widgets import DateInput
from django.forms.widgets import TimeInput
from django.forms.widgets import MultiWidget
from django.utils.translation import gettext_lazy as _


class DateWidget(DateInput):
    """
    Native date picker.

    The value MUST be rendered as ISO 8601 — that is what the HTML spec
    requires of <input type="date">, regardless of the locale the browser
    displays it in. Upstream formatted it with the active locale's last
    DATE_INPUT_FORMAT, which under sv produced a value the browser silently
    refused, so editing an event showed an empty date field.
    """

    input_type = "date"
    template_name = "django/forms/widgets/input.html"

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("format", "%Y-%m-%d")
        super().__init__(*args, **kwargs)


class TimeWidget(TimeInput):
    """
    Native time picker.

    Replaces upstream's SelectTimeWidget, which rendered two <select> boxes —
    25 hour options and *60* minute options — for every start and end time on
    the form. <input type="time"> gives phones their native wheel and desktop
    a proper spinner, needs no JavaScript, and posts a single value Django
    parses without help.

    As with dates, the value attribute must be 24-hour HH:MM whatever the
    browser chooses to display.
    """

    input_type = "time"
    template_name = "django/forms/widgets/input.html"

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("format", "%H:%M")
        attrs = kwargs.pop("attrs", None) or {}
        # Five-minute granularity: village events do not start at 19:07, and a
        # coarse step makes the native spinner far quicker to use.
        attrs.setdefault("step", 300)
        kwargs["attrs"] = attrs
        super().__init__(*args, **kwargs)


class SplitDateTimeWidget(MultiWidget):
    """
    A widget that splits datetime input into two <input type="text"> boxes.
    """

    supports_microseconds = False
    template_name = "django/forms/widgets/splitdatetime.html"

    def __init__(self, attrs=None, time_format=None, date_attrs=None, time_attrs=None):
        widgets = (
            DateWidget(),
            TimeWidget(),
        )
        super().__init__(widgets)

    def decompress(self, value):
        if value:
            value = to_current_timezone(value)
            return [value.date(), value.time()]
        return [None, None]


class ImageInput(ClearableFileInput):
    template_name = "calendar/forms/widgets/image.html"
    input_text = _("Replace image")
    initial_text = ""
