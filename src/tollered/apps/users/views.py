import uuid
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import RedirectURLMixin
from django.http.response import HttpResponseRedirect
from django.shortcuts import redirect
from django.shortcuts import resolve_url
from django.urls import reverse
from django.urls.base import reverse_lazy
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.generic import CreateView
from django.views.generic import DetailView
from django.views.generic import ListView
from django.views.generic.base import RedirectView
from django.views.generic.base import TemplateView
from django.views.generic.edit import FormView
from django.views.generic.edit import UpdateView
from ratelimit.decorators import ratelimit

from . import email
from . import forms
from . import models


# Marks a browser as "has an account here", so /users/login/ can skip the
# new-vs-returning chooser on later visits. Set on a successful login or
# signup rather than on the click itself: someone who picks "I'm new" and
# creates an account is a *returning* user next time, so replaying their
# choice would send them back to signup. Carries no personal data.
ACCOUNT_COOKIE = "tollered_konto"
ACCOUNT_COOKIE_MAX_AGE = 60 * 60 * 24 * 365


def remember_account(response):
    """Stamp a response as coming from a browser that has an account."""
    response.set_cookie(
        ACCOUNT_COOKIE,
        "1",
        max_age=ACCOUNT_COOKIE_MAX_AGE,
        secure=getattr(settings, "SESSION_COOKIE_SECURE", False),
        httponly=True,
        samesite="Lax",
    )
    return response


class PasswordResetView(auth_views.PasswordResetView):
    """
    This view is pretty much replaced by the current login view, which
    implements the 1-time password login.
    """

    email_template_name = "users/password_reset_email.html"
    success_url = reverse_lazy("users:password_reset_done")


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    success_url = reverse_lazy("users:password_reset_complete")


class PasswordChangeView(auth_views.PasswordChangeView):
    success_url = reverse_lazy("users:password_change_done")


class LoginView(FormView, RedirectURLMixin):
    template_name = "users/login.html"
    form_class = forms.EmailLogin
    redirect_field_name = "next"

    @method_decorator(
        ratelimit(
            group="tollered_noauth", key="ip", rate="10/d", method="POST", block=True
        )
    )
    @method_decorator(
        ratelimit(
            group="tollered_noauth", key="ip", rate="8/h", method="POST", block=True
        )
    )
    def dispatch(self, request, *args, **kwargs):
        if request.GET.get("next", "") and request.method == "GET":
            messages.info(request, _("Please log in before proceeding"))
        return super().dispatch(request, *args, **kwargs)

    def show_chooser(self):
        """
        Whether to show the new-vs-returning chooser rather than the sign-in
        form. A POST is always a submitted sign-in form, so never the chooser.
        """
        if self.request.method == "POST":
            return False
        steg = self.request.GET.get("steg")
        if steg == "in":
            return False
        if steg == "val":
            return True
        # No explicit step: skip the chooser once this browser is known to
        # have an account.
        return not self.request.COOKIES.get(ACCOUNT_COOKIE)

    def get_template_names(self):
        if self.show_chooser():
            return ["users/login_choice.html"]
        return ["users/login.html"]

    def get_context_data(self, **kwargs):
        c = FormView.get_context_data(self, **kwargs)
        c["next"] = self.request.GET.get("next", "")
        c["password_form"] = forms.PasswordLogin()
        c["has_account_cookie"] = bool(self.request.COOKIES.get(ACCOUNT_COOKIE))
        return c

    def form_valid(self, form):
        messages.success(self.request, "Check your inbox")
        user = None
        try:
            user = models.User.objects.get(
                email=form.cleaned_data["email"], is_active=True
            )
            passphrase = user.set_token()
            mail = email.UserToken(
                self.request,
                passphrase=passphrase,
                user=user,
                next=self.request.POST.get(self.redirect_field_name, ""),
            )
            # Suppress output, users cannot know whether this went well or not
            mail.send_with_feedback(no_message=True)
        except models.User.DoesNotExist:
            # The email did not exist, but we are not going to do anything differently because of this.
            pass
        self.request.session["email_token"] = form.cleaned_data["email"]

        # Redirect straight to a valid token login page or a dummy one in case
        # we allow for this...
        if getattr(settings, "TOLLERED_TOKEN_ALLOW_REDIRECT", False):
            return redirect(
                "users:login_token", token=user.token_uuid if user else uuid.uuid4()
            )
        else:
            return redirect("users:login_token_sent")


class LoginPasswordView(FormView, RedirectURLMixin):
    template_name = "users/login_password.html"
    form_class = forms.PasswordLogin
    redirect_field_name = "next"

    @method_decorator(
        ratelimit(
            group="tollered_noauth", key="ip", rate="30/d", method="POST", block=True
        )
    )
    @method_decorator(
        ratelimit(
            group="tollered_noauth", key="ip", rate="8/h", method="POST", block=True
        )
    )
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        login(self.request, form.user_cache, backend=None)
        return remember_account(HttpResponseRedirect(self.get_success_url()))

    def get_success_url(self):
        url = self.get_redirect_url()
        return url or resolve_url(settings.LOGIN_REDIRECT_URL)

    def get_redirect_url(self):
        """Return the user-originating redirect URL if it's safe."""
        redirect_to = self.request.POST.get(
            self.redirect_field_name, self.request.GET.get(self.redirect_field_name, "")
        )
        url_is_safe = url_has_allowed_host_and_scheme(
            url=redirect_to,
            allowed_hosts=self.get_success_url_allowed_hosts(),
            require_https=self.request.is_secure(),
        )
        return redirect_to if url_is_safe else ""


class LoginTokenSentView(TemplateView):
    template_name = "users/login_token_sent.html"

    def get(self, request, *args, **kwargs):
        # Reached directly (bookmark, refresh after the session expired) there
        # is nothing to confirm, so send the visitor back to the login form
        # rather than raising a KeyError on the missing session key.
        if not request.session.get("email_token"):
            return redirect("users:login")
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        c = TemplateView.get_context_data(self, **kwargs)
        c["email_token"] = self.request.session.get("email_token", "")
        return c


class LoginTokenView(FormView, RedirectURLMixin):
    template_name = "users/login_token.html"
    form_class = forms.TokenLogin
    redirect_field_name = "next"

    @method_decorator(
        ratelimit(
            group="tollered_noauth", key="ip", rate="30/d", method="POST", block=True
        )
    )
    @method_decorator(
        ratelimit(
            group="tollered_noauth", key="ip", rate="8/h", method="POST", block=True
        )
    )
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = FormView.get_form_kwargs(self)
        kwargs["token_uuid"] = self.kwargs["token"]
        return kwargs

    def get_context_data(self, **kwargs):
        c = FormView.get_context_data(self, **kwargs)
        c["next"] = self.request.POST.get(
            self.redirect_field_name, self.request.GET.get(self.redirect_field_name, "")
        )
        c["TOLLERED_TOKEN_ALLOW_REDIRECT"] = getattr(
            settings, "TOLLERED_TOKEN_ALLOW_REDIRECT", False
        )
        return c

    def form_valid(self, form):
        # Find a suitable backend.
        form.user.use_token()
        login(self.request, form.user, backend=settings.AUTHENTICATION_BACKENDS[0])

        # A freshly confirmed account has no name yet, and a name is what shows
        # on everything they post. Ask once, here, rather than letting the
        # first event go out signed "Namnlös användare". Only for accounts that
        # just came through signup — an existing user who has never set a nick
        # should not be diverted every time they log in.
        pending_id = self.request.session.pop("user_confirm_pending_id", None)
        if pending_id == form.user.pk and not form.user.nick:
            url = reverse("users:update") + "?valkommen=1"
            next_url = self.get_redirect_url()
            if next_url:
                url += "&next=" + quote(next_url)
            return remember_account(HttpResponseRedirect(url))

        return remember_account(HttpResponseRedirect(self.get_success_url()))

    def get_success_url(self):
        url = self.get_redirect_url()
        return url or resolve_url(settings.LOGIN_REDIRECT_URL)

    def get_redirect_url(self):
        """Return the user-originating redirect URL if it's safe."""
        redirect_to = self.request.POST.get(
            self.redirect_field_name, self.request.GET.get(self.redirect_field_name, "")
        )
        url_is_safe = url_has_allowed_host_and_scheme(
            url=redirect_to,
            allowed_hosts=self.get_success_url_allowed_hosts(),
            require_https=self.request.is_secure(),
        )
        return redirect_to if url_is_safe else ""


class SignupView(FormView):
    template_name = "users/signup.html"
    form_class = forms.SignupForm
    redirect_field_name = "next"

    @method_decorator(
        ratelimit(
            group="tollered_noauth", key="ip", rate="10/d", method="POST", block=True
        )
    )
    @method_decorator(
        ratelimit(
            group="tollered_noauth", key="ip", rate="5/h", method="POST", block=True
        )
    )
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        c = FormView.get_context_data(self, **kwargs)
        c["next"] = self.request.POST.get(
            self.redirect_field_name, self.request.GET.get(self.redirect_field_name, "")
        )
        return c

    def form_valid(self, form):
        next_url = self.request.POST.get("next", "")
        try:
            user = models.User.objects.get(email=form.cleaned_data["email"])
            passphrase = user.set_token()
            mail = email.UserToken(
                self.request, passphrase=passphrase, user=user, next=next_url
            )
            mail.send_with_feedback(success_msg=_("Check your inbox"))
            messages.success(
                self.request,
                _("If the email isn't there in 2 minutes, check your spam folder."),
            )
        except models.User.DoesNotExist:
            user = models.User.objects.create_user(email=form.cleaned_data["email"])
            user.is_active = True  # The user is active by default
            user.save()
            passphrase = user.set_token()
            mail = email.UserConfirm(
                self.request, passphrase=passphrase, user=user, next=next_url
            )
            # Give the same feedback regardless so this isn't used to lookup
            # email addresses
            mail.send_with_feedback(success_msg=_("Check your inbox"))

        self.request.session["user_confirm_pending_id"] = user.id

        # Redirect straight to a valid token login page or a dummy one in case
        # we allow for this...
        if getattr(settings, "TOLLERED_TOKEN_ALLOW_REDIRECT", False):
            url = reverse(
                "users:login_token",
                kwargs={"token": user.token_uuid if user else uuid.uuid4()},
            )
            if next_url:
                url += "?next=" + quote(next_url)
            return redirect(url)
        else:
            return redirect("users:signup_confirm")


class SignupConfirmView(TemplateView):
    """
    This confirms signup is taking place, but without giving feedback on a
    registered email, so we don't inform anyone about users currently in the
    system.
    """

    template_name = "users/signup_confirm.html"


class SignupConfirmRedirectView(RedirectView):
    def get_redirect_url(self):
        uuid = self.kwargs["uuid"]
        if self.kwargs["token"] == forms.get_confirm_code(uuid):
            redirect("users:confirmed")  # TODO
        redirect("users:confirm_nope")  # TODO


class UserUpdate(UpdateView):
    template_name = "users/update.html"
    form_class = forms.UpdateForm

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_object(self, queryset=None):
        self.user = models.User.objects.get(id=self.request.user.id)
        return self.user

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.user
        return kwargs

    def get_initial(self):
        initial = super().get_initial()
        initial["language_code"] = self.user.language_code or self.request.LANGUAGE_CODE
        return initial

    def form_valid(self, form):
        user = form.save()
        new_password = form.cleaned_data.get("new_password1")
        if new_password:
            user = authenticate(username=user.get_username(), password=new_password)
            login(self.request, user)
        messages.success(
            self.request,
            _("Your profile updates were saved."),
        )
        # Came here from the welcome prompt with somewhere to be? Carry on.
        next_url = self.request.POST.get("next") or ""
        if next_url and url_has_allowed_host_and_scheme(
            url=next_url,
            allowed_hosts={self.request.get_host()},
            require_https=self.request.is_secure(),
        ):
            return redirect(next_url)
        # Filling in the profile is the last step of signing up, and a name in
        # a form field explains nothing about what this place is. Someone who
        # got here from the welcome prompt, with nowhere particular to be, is
        # sent on to the walkthrough rather than back to the form they just
        # submitted.
        if self.request.POST.get("valkommen") == "1":
            return redirect("users:welcome")
        return redirect("users:update")

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        c["is_welcome"] = self.request.GET.get("valkommen") == "1"
        c["next"] = self.request.GET.get("next", "")
        return c


class WelcomeView(TemplateView):
    """
    The walkthrough a new account lands on once its profile is saved: what the
    calendar is, how to put something in it, and what groups and places are
    for. Reachable on its own afterwards, from the profile page.
    """

    template_name = "users/welcome.html"

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        if self.request.htmx:
            c["base_template_name"] = "base_partial.html"
        else:
            c["base_template_name"] = "base.html"
        return c


class TokenListView(ListView):
    model = models.UserApiToken
    template_name = "users/token_list.html"
    context_object_name = "tokens"

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return self.request.user.tokens.all().order_by("-revoked", "created")


class TokenCreateView(CreateView):
    template_name = "users/token_create.html"
    form_class = forms.UserTokenForm

    @method_decorator(
        ratelimit(
            group="tollered_noauth", key="ip", rate="10/d", method="POST", block=True
        )
    )
    @method_decorator(
        ratelimit(
            group="tollered_noauth", key="ip", rate="5/h", method="POST", block=True
        )
    )
    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        """If the form is valid, save the associated model."""
        self.object = form.save(commit=False)
        self.object.user = self.request.user
        self.object.save()
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("users:token_detail", kwargs={"pk": self.object.pk})


class TokenDetailView(DetailView):
    model = models.UserApiToken
    template_name = "users/token_detail.html"
    context_object_name = "token"

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return self.request.user.tokens.all()

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        token = c["token"]
        c["can_view"] = not token.viewed
        if c["can_view"]:
            token.viewed = True
            token.save()
        return c


class TokenRevokeView(DetailView):
    model = models.UserApiToken
    template_name = "users/token_revoked.html"
    context_object_name = "token"

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return self.request.user.tokens.all()

    def get_context_data(self, **kwargs):
        c = super().get_context_data(**kwargs)
        token = c["token"]
        token.revoked = True
        token.save()
        return c
