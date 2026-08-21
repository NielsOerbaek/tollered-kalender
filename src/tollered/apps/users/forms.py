import random

from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.tokens import default_token_generator
from django.forms import SplitDateTimeField
from django.forms.models import inlineformset_factory
from django.utils.translation import gettext_lazy as _

from . import models
from ..calendar.widgets import SplitDateTimeWidget


def get_confirm_code(email):
    return default_token_generator(email)[:7]


class EmailLogin(forms.Form):
    email = forms.EmailField(
        label=_("Email"),
        required=True,
        widget=forms.EmailInput(attrs={"autofocus": True}),
    )

    def clean_email(self):
        email = self.cleaned_data.get("email")
        if email:
            return email.lower()


class PasswordLogin(AuthenticationForm):
    def clean_username(self):
        username = self.cleaned_data.get("username")
        if username:
            return username.lower()


class TokenLogin(forms.Form):
    def __init__(self, *args, **kwargs):
        self.token_uuid = kwargs.pop("token_uuid")
        super().__init__(*args, **kwargs)

    token_passphrase = forms.CharField(
        label=_("1-time code"),
        help_text=_(
            "The code appears in an email just sent. Type or copy-paste it here."
        ),
        required=True,
    )

    def clean_token_passphrase(self):
        token_passphrase = self.cleaned_data.get("token_passphrase")
        hashed_passphrase = models.User.get_token_uuid_hashed_with_passphrase(
            self.token_uuid, token_passphrase
        )
        try:
            self.user = models.User.objects.token_eligible().get(
                token_uuid=self.token_uuid,
                token_uuid_hashed_with_passphrase=hashed_passphrase,
            )
            return token_passphrase
        except models.User.DoesNotExist:
            raise forms.ValidationError(
                "Not correct - did your token expire or did you enter it wrongly?"
            )


bot_questions_answers = [
    (_("Are you a 'bot' or a 'human'?"), _("human")),
    (
        _("What do you do when you are not awake? Starts with S, ends with P."),
        _("sleep"),
    ),
    (
        _(
            "Toilets. We all use them. After which we... [fl*sh]. Just write that word here."
        ),
        _("flush"),
    ),
]


class SignupForm(forms.Form):
    """
    This is the form for signing up.. it doesn't contain anything but will
    just create a new empty user object and send an email. If the email already
    exists, it will send a login token.
    """

    bot_q = forms.IntegerField(widget=forms.HiddenInput(), required=True)

    email = forms.EmailField(label=_("Email"), required=True)

    no_bots = forms.CharField(label=_("Are you a bot?"))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            question_choice = int(self.data.get("bot_q", False)) or random.randint(
                0, len(bot_questions_answers) - 1
            )
        except (IndexError, ValueError):
            question_choice = random.randint(0, len(bot_questions_answers) - 1)
        question = bot_questions_answers[question_choice]
        self.fields["no_bots"].label = question[0]
        self.answer = question[1]
        self.fields["bot_q"].initial = question_choice

    def clean_no_bots(self):
        correct_answer = self.cleaned_data.get("bot_q")
        if correct_answer is None:
            raise forms.ValidationError("Nah, you seem like a bot")
        if (
            self.cleaned_data["no_bots"].lower()
            == bot_questions_answers[correct_answer][1].lower()
        ):
            return self.cleaned_data["no_bots"].lower()
        raise forms.ValidationError("Nah, you seem like a bot")

    def clean_email(self):
        email = self.cleaned_data.get("email")
        if email:
            return email.lower()


class UpdateForm(SetPasswordForm, forms.ModelForm):
    change_password = forms.BooleanField(required=False, initial=False)

    def clean_new_password2(self):
        password1 = self.cleaned_data.get("new_password1")
        password2 = self.cleaned_data.get("new_password2")
        if password1 and password2:
            if password1 != password2:
                raise forms.ValidationError(
                    self.error_messages["password_mismatch"],
                    code="password_mismatch",
                )
        if password2:
            password_validation.validate_password(password2, self.user)
        return password2

    def __init__(self, user, *args, **kwargs):
        super().__init__(user, *args, **kwargs)
        self.fields["new_password1"].required = False
        self.fields["new_password2"].required = False

    def save(self, commit=True):
        password = self.cleaned_data["new_password1"]
        if password and self.cleaned_data.get("change_password"):
            self.user.set_password(password)
        if commit:
            self.user.save()
        return self.user

    def clean_bio(self):
        # max_length on a TextField is not enforced by the database, only by
        # the form — state the limit rather than truncating silently.
        bio = (self.cleaned_data.get("bio") or "").strip()
        if len(bio) > 400:
            raise forms.ValidationError(
                "Håll presentationen under 400 tecken (du har {}).".format(len(bio))
            )
        return bio

    class Meta:
        model = models.User
        fields = (
            "nick",
            "bio",
            "language_code",
        )
        labels = {
            "nick": "Namn",
        }
        help_texts = {
            "nick": (
                "Visas på det du lägger upp. Ditt riktiga namn eller vad "
                "grannarna kallar dig — inte din e-postadress."
            ),
        }
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 4, "maxlength": 400}),
        }


class LocationForm(forms.ModelForm):
    update_events = forms.BooleanField(
        initial=True,
        required=False,
        help_text=_(
            "Update future events with new location details. If you change the name or address of the location, you should also choose to update future events. If you leave this unchecked, you can change events individually afterwards."
        ),
    )

    opening_hours = forms.BooleanField(
        initial=False,
        required=False,
    )

    def save(self, commit=True):
        location = super().save(commit=commit)
        if self.cleaned_data["update_events"]:
            location.events_here.future().update(
                venue_name=location.name,
                street=location.street,
                city=location.city,
                zip_code=location.zip_code,
            )
        return location

    class Meta:
        model = models.Location
        fields = ("name", "description", "owner_email", "street", "city", "zip_code")


class GroupForm(forms.ModelForm):
    class Meta:
        model = models.Group
        fields = (
            "name",
            "description",
            "owner_email",
        )


class GroupLinkForm(forms.ModelForm):
    class Meta:
        model = models.GroupLink
        fields = ("link",)


GroupLinkFormSet = inlineformset_factory(
    models.Group, models.GroupLink, GroupLinkForm, extra=5, max_num=5
)


class UserTokenForm(forms.ModelForm):
    expiry = SplitDateTimeField(
        widget=SplitDateTimeWidget(),
        required=False,
        help_text="Set a date when the token should expire. You can leave this empty if the token shouldn't expire.",
    )

    class Meta:
        model = models.UserApiToken
        fields = ["expiry", "comment"]
        help_texts = {
            "comment": "It's a good idea to write a comment about where the token is used so it's easy to revoke later. For instance 'test token' or 'shared with devs'.",
        }


class GroupInviteForm(forms.Form):
    """Invite one email address into a group."""

    email = forms.EmailField(
        label="E-postadress",
        help_text=(
            "Personen får ett mejl med en länk. Hen behöver logga in med just "
            "den här adressen för att gå med."
        ),
    )

    def __init__(self, *args, **kwargs):
        self.group = kwargs.pop("group")
        super().__init__(*args, **kwargs)

    def clean_email(self):
        email = (self.cleaned_data["email"] or "").strip().lower()

        if self.group.members.filter(email__iexact=email).exists():
            raise forms.ValidationError("Den personen är redan med i gruppen.")

        return email
