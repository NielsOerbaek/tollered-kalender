import logging

from django.contrib import messages
from django.contrib.sites.shortcuts import get_current_site
from django.core.mail.message import EmailMultiAlternatives
from django.template import TemplateDoesNotExist
from django.template import loader
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext_lazy as _

logger = logging.getLogger(__name__)


class BaseEmail(EmailMultiAlternatives):
    """
    Multipart mail: the .txt template is the plain-text part, and a matching
    .html template (same path, .html suffix) is attached as the rich
    alternative when one exists.

    Upstream sent plain text only. Keeping the text part as the body — rather
    than sending HTML alone — means the mail still reads correctly in clients
    that refuse HTML, and it keeps spam scores down.
    """

    template = "users/mail/base.txt"
    # Optional: an HTML counterpart. Defaults to `template` with .html instead
    # of .txt, so subclasses get it for free by just adding the file.
    template_html = None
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

        html = self.get_html_body()
        if html:
            self.attach_alternative(html, "text/html")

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

    def get_html_body(self):
        """
        Render the HTML alternative, or return None if this mail has no HTML
        template. A missing template is normal, not an error.
        """
        name = self.template_html
        if not name:
            if not self.template.endswith(".txt"):
                return None
            name = self.template[: -len(".txt")] + ".html"

        def render():
            try:
                return loader.render_to_string(name, self.get_context_data())
            except TemplateDoesNotExist:
                return None

        if self.user and self.user.language_code:
            with translation.override(self.user.language_code):
                return render()
        return render()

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
        except Exception:
            # Upstream caught only RuntimeError, but a real SMTP backend raises
            # smtplib.SMTPException / OSError / socket.timeout — none of which
            # are RuntimeError. With Resend wired up that meant a mail-server
            # hiccup turned the login page into a 500 instead of a message.
            logger.exception("Failed sending %r to %s", self.subject, self.to)
            messages.error(
                self.request, _("Not sent, something wrong with the mail server.")
            )


class UserConfirm(BaseEmail):
    template = "users/mail/new_account_token_login.txt"
    default_subject = _("Tollereds kalender: New account")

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
    default_subject = _("Tollereds kalender: 1-time login")

    def __init__(self, *args, **kwargs):
        self.next = kwargs.pop("next", None)
        self.passphrase = kwargs.pop("passphrase")
        super().__init__(*args, **kwargs)

    def get_context_data(self):
        c = super().get_context_data()
        c["next"] = self.next
        c["token_passphrase"] = self.passphrase
        return c


class UserEventPublishReminder(BaseEmail):
    template = "users/mail/event_publish_reminder.txt"
    default_subject = _("Tollereds kalender: Remember to publish")

    def __init__(self, *args, **kwargs):
        super().__init__(None, *args, **kwargs)


class GroupInvite(BaseEmail):
    """Invitation to join a group. Sent to an address, not to a User."""

    template = "users/mail/group_invite.txt"
    default_subject = _("Tollereds kalender: Invitation to a group")

    def __init__(self, request, *args, **kwargs):
        self.invitation = kwargs.pop("invitation")
        kwargs.setdefault("to", [self.invitation.email])
        super().__init__(request, *args, **kwargs)

    def get_context_data(self):
        c = super().get_context_data()
        c["invitation"] = self.invitation
        c["group"] = self.invitation.group
        c["invited_by"] = self.invitation.invited_by
        c["accept_url"] = reverse(
            "calendar:group_invite_accept", kwargs={"token": self.invitation.token}
        )
        return c
