from django.contrib import messages
from django.contrib.sites.shortcuts import get_current_site
from django.core.mail.message import EmailMessage
from django.template import loader
from django.utils import translation
from django.utils.translation import gettext_lazy as _


class BaseEmail(EmailMessage):

    template = "users/mail/base.txt"
    # Optional: Set to a template path for subject
    template_subject = None
    default_subject = "SET SUBJECT HERE"

    def __init__(self, request, *args, **kwargs):
        self.context = kwargs.pop("context", {})
        self.user = kwargs.pop("user", None)
        if self.user:
            kwargs["to"] = [self.user.email]
            self.context["user"] = self.user
            self.context["recipient_name"] = self.user.get_display_name()

        # Necessary to set request before instantiating body and subject
        self.request = request
        kwargs.setdefault("subject", self.get_subject())
        kwargs.setdefault("body", self.get_body())

        super().__init__(*args, **kwargs)

    def get_context_data(self):
        c = self.context
        site = get_current_site(self.request)
        c["request"] = self.request
        c["domain"] = site.domain
        c["site_name"] = site.name
        c["protocol"] = (
            "http" if self.request and not self.request.is_secure() else "https"
        )
        return c

    def get_body(self):
        if self.user and self.user.language_code:
            with translation.override(self.user.language_code):
                body = loader.render_to_string(self.template, self.get_context_data())
        else:
            body = loader.render_to_string(self.template, self.get_context_data())
        return body

    def get_subject(self):
        if self.user and self.user.language_code:
            with translation.override(self.user.language_code):
                if self.template_subject:
                    subject = loader.render_to_string(
                        self.template_subject, self.get_context_data()
                    ).strip()
                else:
                    subject = str(self.default_subject)
        else:
            if self.template_subject:
                subject = loader.render_to_string(
                    self.template_subject, self.get_context_data()
                ).strip()
            else:
                subject = str(self.default_subject)
        return subject

    def send_with_feedback(self, success_msg=None, no_message=False):
        if not success_msg:
            success_msg = _("Email successfully sent to {}".format(", ".join(self.to)))
        try:
            self.send(fail_silently=False)
            if not no_message:
                messages.success(self.request, success_msg)
        except RuntimeError:
            messages.error(
                self.request, _("Not sent, something wrong with the mail server.")
            )


class UserConfirm(BaseEmail):

    template = "users/mail/new_account_token_login.txt"
    default_subject = _("Duk Op: New account")

    def __init__(self, *args, **kwargs):
        self.next = kwargs.pop("next", None)
        self.passphrase = kwargs.pop("passphrase")
        super().__init__(*args, **kwargs)

    def get_context_data(self):
        c = super().get_context_data()
        c["next"] = self.next
        c["token_passphrase"] = self.passphrase
        return c


class UserToken(BaseEmail):

    template = "users/mail/token_login.txt"
    default_subject = _("Duk Op: 1-time login")

    def __init__(self, *args, **kwargs):
        self.next = kwargs.pop("next", None)
        self.passphrase = kwargs.pop("passphrase")
        super().__init__(*args, **kwargs)

    def get_context_data(self):
        c = super().get_context_data()
        c["next"] = self.next
        c["token_passphrase"] = self.passphrase
        return c


class AdminEventPublished(BaseEmail):

    template = "users/mail/admin_event_published.txt"
    template_subject = "users/mail/admin_event_published_subject.txt"

    def __init__(self, *args, **kwargs):
        super().__init__(None, *args, **kwargs)


class AdminEventUnlisted(BaseEmail):

    template = "users/mail/admin_event_unlisted.txt"
    default_subject = _("Duk Op: Unlisted event")

    def __init__(self, *args, **kwargs):
        super().__init__(None, *args, **kwargs)


class UserEventPublishReminder(BaseEmail):

    template = "users/mail/event_publish_reminder.txt"
    default_subject = _("Duk Op: Remember to publish")

    def __init__(self, *args, **kwargs):
        super().__init__(None, *args, **kwargs)
