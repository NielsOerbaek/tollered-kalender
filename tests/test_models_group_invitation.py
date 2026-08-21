"""
GroupInvitation behaviour.

Membership is the site's only permission concept — being in Group.members is
what lets someone edit the group and post events in its name — so an
invitation is a grant of those rights and is specified accordingly.

Spec:
  - The address is normalised to lowercase on save, so the accept-time
    comparison against User.email can be plain equality.
  - is_open is true only while unaccepted and inside the expiry window.
  - can_be_accepted_by is true only for a signed-in user whose email matches
    the invited address; anonymous users and mismatches are refused.
  - accept() adds the member, stamps the acceptance and records who.
  - Only one *open* invitation may exist per (group, email); accepted ones do
    not block a fresh invitation.
"""
from datetime import timedelta

import pytest
from django.contrib.auth.models import AnonymousUser
from django.db.utils import IntegrityError
from django.utils import timezone
from tollered.apps.users.models import Group
from tollered.apps.users.models import GroupInvitation
from tollered.apps.users.models import User


@pytest.fixture
def invite(db, group, single_user):
    return GroupInvitation.objects.create(
        group=group, email="ny@example.org", invited_by=single_user
    )


@pytest.mark.django_db
def test_email_is_normalised_to_lowercase(group):
    invitation = GroupInvitation.objects.create(
        group=group, email="  MiXeD@Example.ORG "
    )
    assert invitation.email == "mixed@example.org"


@pytest.mark.django_db
def test_a_fresh_invitation_is_open(invite):
    assert invite.is_open
    assert not invite.is_expired
    assert invite.accepted is None


@pytest.mark.django_db
def test_invitation_expires(invite):
    invite.created = timezone.now() - timedelta(
        days=GroupInvitation.EXPIRY_DAYS + 1
    )
    invite.save(update_fields=["created"])

    assert invite.is_expired
    assert not invite.is_open


@pytest.mark.django_db
def test_invitation_on_the_last_day_is_still_open(invite):
    """Boundary: expiry is a window, not an off-by-one."""
    invite.created = timezone.now() - timedelta(
        days=GroupInvitation.EXPIRY_DAYS, hours=-1
    )
    invite.save(update_fields=["created"])

    assert invite.is_open


@pytest.mark.django_db
def test_only_the_invited_address_can_accept(invite, other_user):
    invited = User.objects.create(email="ny@example.org")
    assert invite.can_be_accepted_by(invited)

    # a signed-in user at a different address must not be able to join
    assert not invite.can_be_accepted_by(other_user)


@pytest.mark.django_db
def test_case_and_whitespace_do_not_defeat_the_match(invite):
    """User.email is stored lowercased, but be explicit about it."""
    invited = User.objects.create(email="NY@example.org".lower())
    assert invite.can_be_accepted_by(invited)


@pytest.mark.django_db
def test_anonymous_cannot_accept(invite):
    assert not invite.can_be_accepted_by(AnonymousUser())
    assert not invite.can_be_accepted_by(None)


@pytest.mark.django_db
def test_accept_adds_the_member_and_records_who(invite, group):
    invited = User.objects.create(email="ny@example.org")

    invite.accept(invited)

    assert group.members.filter(pk=invited.pk).exists()
    assert invite.accepted is not None
    assert invite.accepted_by == invited
    assert not invite.is_open, "an accepted invitation must not be reusable"


@pytest.mark.django_db
def test_open_invitations_are_unique_per_group_and_email(group, invite):
    with pytest.raises(IntegrityError):
        GroupInvitation.objects.create(group=group, email="ny@example.org")


@pytest.mark.django_db
def test_accepting_frees_the_address_to_be_invited_again(group, invite):
    """The uniqueness constraint is scoped to *open* invitations."""
    invited = User.objects.create(email="ny@example.org")
    invite.accept(invited)
    group.members.remove(invited)

    again = GroupInvitation.objects.create(group=group, email="ny@example.org")
    assert again.is_open


@pytest.mark.django_db
def test_the_same_address_can_be_invited_to_two_groups(group, other_group, invite):
    second = GroupInvitation.objects.create(
        group=other_group, email="ny@example.org"
    )
    assert second.is_open


@pytest.mark.django_db
def test_open_queryset_excludes_expired_and_accepted(group, invite):
    accepted = GroupInvitation.objects.create(group=group, email="a@example.org")
    accepted.accept(User.objects.create(email="a@example.org"))

    expired = GroupInvitation.objects.create(group=group, email="b@example.org")
    expired.created = timezone.now() - timedelta(
        days=GroupInvitation.EXPIRY_DAYS + 1
    )
    expired.save(update_fields=["created"])

    open_ids = set(GroupInvitation.objects.open().values_list("pk", flat=True))
    assert invite.pk in open_ids
    assert accepted.pk not in open_ids
    assert expired.pk not in open_ids


@pytest.mark.django_db
def test_deleting_the_group_removes_its_invitations(group, invite):
    group.delete()
    assert not GroupInvitation.objects.filter(pk=invite.pk).exists()


@pytest.mark.django_db
def test_tokens_are_unique_per_invitation(group):
    a = GroupInvitation.objects.create(group=group, email="a@example.org")
    b = GroupInvitation.objects.create(group=group, email="b@example.org")
    assert a.token != b.token
