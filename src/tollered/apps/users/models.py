import hashlib
import random
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractBaseUser
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class UserManager(BaseUserManager):
    """The user manager class."""

    def token_eligible(self):
        return (
            self.filter(is_active=True, token_expiry__gte=timezone.now())
            .exclude(token_uuid=None)
            .exclude(token_uuid_hashed_with_passphrase=None)
            .exclude(token_uuid_hashed_with_passphrase="")
        )

    def create_user(self, password: str = None, **kwargs):
        user = self.model(**kwargs)
        user.email = user.email.lower()
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save()
        return user

    def create_superuser(self, password: str, **kwargs):
        user = self.create_user(password=password, **kwargs)
        user.is_staff = True
        user.is_superuser = True
        user.save(update_fields=["is_staff", "is_superuser"])
        return user


class GroupQuerySet(models.QuerySet):
    def locations(self):
        """Returns queryset of active events"""
        return self.exclude(location=None)

    def groups_only(self):
        """Returns queryset of active events"""
        return self.filter(location=None)

    def user_can_add_event(self, user):
        """Returns all groups/locations that user can add events for"""
        return self.filter(Q(is_restricted=False) | Q(members=user), deactivated=False)


class User(PermissionsMixin, AbstractBaseUser):
    EMAIL_FIELD = "email"
    USERNAME_FIELD = "email"

    objects = UserManager()

    nick = models.CharField(
        max_length=60,
        null=True,
        blank=True,
        verbose_name=_("Nickname"),
        help_text=_(
            "This name is displayed at events that you host or to other members of groups that you are in."
        ),
    )
    bio = models.TextField(
        blank=True,
        max_length=400,
        verbose_name="kort presentation",
        help_text=(
            "Några rader om dig eller vad du håller på med. Visas på händelser "
            "där du står som arrangör. Frivilligt."
        ),
    )
    email = models.EmailField(
        unique=True,
        verbose_name=_("email"),
        help_text=_(
            "Your email address will be used for password resets and notification about your event/submissions."
        ),
    )

    is_active = models.BooleanField(default=True)

    # For the Django admin...
    is_staff = models.BooleanField(default=False)
    is_superuser = models.BooleanField(default=False)

    # Used for confirmations and password reminders to NOT disclose email in URL
    token_uuid = models.UUIDField(default=uuid.uuid4, editable=False, null=True)
    token_expiry = models.DateTimeField(null=True, editable=False)
    token_uuid_hashed_with_passphrase = models.CharField(
        null=True,
        blank=True,
        help_text=_("One time passphrase"),
        max_length=128,
    )

    language_code = models.CharField(
        max_length=8,
        verbose_name=_("Preferred language"),
        help_text=_("Communication from the site will be sent to you in this language"),
        null=True,
        default=None,
        choices=settings.LANGUAGES,
    )

    def __str__(self) -> str:
        """Use a useful string representation."""
        return self.get_display_name()

    def get_display_name(self) -> str:
        return self.nick if self.nick else str(_("Unnamed user"))

    get_display_name.short_description = _("Nick")
    get_display_name.admin_order_field = "nick"

    def set_token(self):
        """
        A caution: A user can be inactive or banned, do not expect that calling
        this function should change state/permissions of a user.

        Not to be confused with API tokens!
        """
        # Set this only in memory
        token_passphrase = str(random.randint(0, 100000000)).zfill(8)
        self.token_uuid = uuid.uuid4()
        self.token_expiry = timezone.now() + timedelta(minutes=60)
        self.token_uuid_hashed_with_passphrase = (
            self.get_token_uuid_hashed_with_passphrase(
                str(self.token_uuid), token_passphrase
            )
        )
        self.save()
        return token_passphrase

    @classmethod
    def get_token_uuid_hashed_with_passphrase(cls, token_uuid, passphrase):
        # The entire database cannot be stolen and then used for logging in,
        # attacker needs SECRET_KEY too.
        return hashlib.sha512(
            (settings.SECRET_KEY + passphrase + token_uuid).encode("UTF-8")
        ).hexdigest()

    def use_token(self):
        """
        When logging in, mark a token as used.

        Not to be confused with API tokens!
        """
        self.token_uuid = None
        self.token_uuid_hashed_with_passphrase
        self.save()

    class Meta:
        verbose_name = _("User")
        verbose_name_plural = _("Users")


class Group(models.Model):
    name = models.CharField(
        max_length=255,
        verbose_name=_("name"),
    )
    members = models.ManyToManyField(User, related_name="tollered_groups", blank=True)

    is_restricted = models.BooleanField(
        default=False,
        help_text=_("Do not allow others to add events to this group"),
    )

    deactivated = models.BooleanField(
        default=False,
        help_text=_("Do not show this group"),
    )

    description = models.TextField(
        blank=True,
        verbose_name=_("description"),
        help_text=_("Enter details, which will be displayed on the group's own page."),
    )

    owner_email = models.EmailField(blank=True, null=True)

    street = models.CharField(
        max_length=255,
        verbose_name=_("street"),
        blank=True,
        null=True,
    )
    city = models.CharField(
        max_length=255,
        verbose_name=_("city"),
        blank=True,
        null=True,
    )
    zip_code = models.CharField(
        verbose_name=_("zip code"),
        blank=True,
        null=True,
        max_length=16,
    )

    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    objects = GroupQuerySet.as_manager()

    class Meta:
        verbose_name = _("Group")
        ordering = ("name",)

    def __str__(self) -> str:
        """Use a useful string representation."""
        return self.name

    def can_edit(self, user):
        if not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        return self.members.filter(pk=user.pk).exists()


class Location(Group):
    """
    A location is a group that also has a physical location. Other groups may
    create events here.

    We don't know yet if the location will have direct moderation rights to
    events hosted in its space.
    """

    class Meta:
        verbose_name = _("Location")
        ordering = ("name",)


class GroupLink(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="links")
    link = models.URLField(blank=True, null=True, max_length=2048)
    priority = models.PositiveSmallIntegerField(
        default=0, help_text=_("0=first, 1=second etc.")
    )
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("priority",)


class UserApiToken(models.Model):
    user = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name="tokens"
    )
    api_token = models.UUIDField(default=uuid.uuid4, editable=False, null=True)
    expiry = models.DateTimeField(null=True, blank=True)
    revoked = models.BooleanField(default=False)
    comment = models.CharField(max_length=512, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)
    viewed = models.BooleanField(
        default=False,
        help_text="A token should be viewed once by the user. Then it will be impossible to view it again.",
    )


class GroupInvitationQuerySet(models.QuerySet):
    def open(self):
        """Invitations that can still be accepted."""
        cutoff = timezone.now() - timedelta(days=GroupInvitation.EXPIRY_DAYS)
        return self.filter(accepted=None, created__gte=cutoff)


class GroupInvitation(models.Model):
    """
    An invitation for an email address to join a Group.

    Membership is the site's only permission concept: being in Group.members
    is what lets someone edit the group and post events as it. So an
    invitation is effectively a grant of those rights, and is treated
    accordingly — single use, time limited, and only acceptable while signed
    in as the address that was invited.

    Upstream's group dashboard promised "Invites coming soon"; this is it.
    """

    EXPIRY_DAYS = 14

    group = models.ForeignKey(
        "users.Group", on_delete=models.CASCADE, related_name="invitations"
    )
    # Stored lowercased to match how User.email is normalised, so the
    # accept-time comparison is a plain equality check.
    email = models.EmailField(verbose_name=_("e-postadress"))
    token = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)

    invited_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sent_group_invitations",
    )
    created = models.DateTimeField(auto_now_add=True)

    accepted = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="accepted_group_invitations",
    )

    objects = GroupInvitationQuerySet.as_manager()

    class Meta:
        ordering = ("-created",)
        verbose_name = _("gruppinbjudan")
        verbose_name_plural = _("gruppinbjudningar")
        constraints = [
            # One live invitation per address per group. Re-inviting deletes
            # the old row first rather than piling up tokens that all work.
            models.UniqueConstraint(
                fields=["group", "email"],
                condition=models.Q(accepted=None),
                name="unique_open_invitation_per_group_email",
            )
        ]

    def __str__(self):
        return "{} -> {}".format(self.email, self.group.name)

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        return super().save(*args, **kwargs)

    @property
    def expires(self):
        return self.created + timedelta(days=self.EXPIRY_DAYS)

    @property
    def is_expired(self):
        if not self.created:
            return False
        return timezone.now() > self.expires

    @property
    def is_open(self):
        return self.accepted is None and not self.is_expired

    def can_be_accepted_by(self, user):
        """
        The invited address must be the one signed in.

        Deliberately strict: the link grants edit rights over a village
        group's page and the ability to post events in its name, so holding
        the link is not on its own enough.
        """
        if not user or not user.is_authenticated:
            return False
        return (user.email or "").strip().lower() == self.email

    def accept(self, user):
        self.group.members.add(user)
        self.accepted = timezone.now()
        self.accepted_by = user
        self.save(update_fields=["accepted", "accepted_by"])
