"""
Groups and invitations.

Membership grants edit rights over a group's page and the ability to post
events in its name, so the permission boundaries here are specified tightly.

Spec:
  - The member list is for members only. A non-member gets 404, not 403, so
    the response does not confirm a group's membership to an outsider.
  - Any member can invite; the invitation mail is multipart.
  - Re-inviting the same address replaces the open invitation rather than
    leaving two live tokens for one grant.
  - Resending rotates the token and restarts the clock; the superseded link
    stops working.
  - Resend and cancel resolve the invitation through the group being viewed,
    so a member of one group cannot touch another group's invitations.
  - Accepting is POST-only (a link scanner must not be able to join someone),
    requires the invited address, and is single use.
  - "Mina grupper" lists only the viewer's own groups, and never the
    viewer's places -- a Location is a Group subclass, so an unfiltered
    members= lookup returns both.
  - Leaving is immediate while others remain. The last member is asked once,
    and on confirming, the group is deactivated rather than left ownerless.
"""

import pytest
from django.core import mail
from django.urls import reverse
from tollered.apps.users.models import GroupInvitation
from tollered.apps.users.models import User


def members_url(group):
    return reverse("calendar:group_members", kwargs={"pk": group.pk})


def accept_url(invitation):
    return reverse("calendar:group_invite_accept", kwargs={"token": invitation.token})


# --- access -----------------------------------------------------------------


@pytest.mark.django_db
def test_member_list_requires_login(client, default_sphere, group):
    response = client.get(members_url(group))
    assert response.status_code == 302
    assert reverse("users:login") in response["Location"]


@pytest.mark.django_db
def test_non_member_gets_404_not_403(client, default_sphere, group, other_user):
    """403 would confirm the group exists and that you are not in it."""
    client.force_login(other_user)
    assert client.get(members_url(group)).status_code == 404


@pytest.mark.django_db
def test_member_sees_the_page(client, default_sphere, group, single_user):
    client.force_login(single_user)
    response = client.get(members_url(group))
    assert response.status_code == 200
    assert single_user.email.encode() in response.content


# --- inviting ---------------------------------------------------------------


@pytest.mark.django_db
def test_member_can_invite(client, default_sphere, group, single_user):
    client.force_login(single_user)
    mail.outbox = []

    response = client.post(members_url(group), {"email": "NY@Example.ORG"})

    assert response.status_code == 302
    invitation = GroupInvitation.objects.get(group=group)
    assert invitation.email == "ny@example.org", "stored lowercased"
    assert invitation.invited_by == single_user
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["ny@example.org"]
    assert mail.outbox[0].alternatives, "invitation mail should be multipart"


@pytest.mark.django_db
def test_cannot_invite_an_existing_member(client, default_sphere, group, single_user):
    client.force_login(single_user)
    response = client.post(members_url(group), {"email": single_user.email})
    assert response.status_code == 200
    assert not GroupInvitation.objects.filter(group=group).exists()


@pytest.mark.django_db
def test_reinviting_replaces_the_open_invitation(
    client, default_sphere, group, single_user
):
    client.force_login(single_user)
    client.post(members_url(group), {"email": "ny@example.org"})
    first = GroupInvitation.objects.get(group=group)

    client.post(members_url(group), {"email": "ny@example.org"})

    remaining = GroupInvitation.objects.filter(group=group)
    assert remaining.count() == 1, "two live tokens for one grant is wrong"
    assert remaining.first().pk != first.pk


# --- resend / cancel --------------------------------------------------------


@pytest.mark.django_db
def test_resend_rotates_the_token_and_restarts_the_clock(
    client, default_sphere, group, single_user
):
    client.force_login(single_user)
    client.post(members_url(group), {"email": "ny@example.org"})
    invitation = GroupInvitation.objects.get(group=group)
    old_token, old_created = invitation.token, invitation.created

    mail.outbox = []
    client.post(members_url(group), {"resend": invitation.pk})

    invitation.refresh_from_db()
    assert len(mail.outbox) == 1
    assert invitation.token != old_token, "the superseded link must stop working"
    assert invitation.created > old_created, "expiry must restart"


@pytest.mark.django_db
def test_cancel_deletes_the_invitation(client, default_sphere, group, single_user):
    client.force_login(single_user)
    client.post(members_url(group), {"email": "ny@example.org"})
    invitation = GroupInvitation.objects.get(group=group)

    client.post(members_url(group), {"cancel": invitation.pk})

    assert not GroupInvitation.objects.filter(pk=invitation.pk).exists()


@pytest.mark.django_db
def test_cannot_touch_another_groups_invitation(
    client, default_sphere, group, other_group, single_user
):
    invitation = GroupInvitation.objects.create(
        group=other_group, email="ny@example.org"
    )
    client.force_login(single_user)

    client.post(members_url(group), {"cancel": invitation.pk})
    assert GroupInvitation.objects.filter(pk=invitation.pk).exists()

    client.post(members_url(group), {"resend": invitation.pk})
    invitation.refresh_from_db()
    assert invitation.accepted is None


# --- accepting --------------------------------------------------------------


@pytest.fixture
def invitation(db, group):
    return GroupInvitation.objects.create(group=group, email="ny@example.org")


@pytest.fixture
def invited_user(db):
    user = User.objects.create(email="ny@example.org")
    user.is_active = True
    user.save()
    return user


@pytest.mark.django_db
def test_get_on_the_invite_link_does_not_join(
    client, default_sphere, group, invitation, invited_user
):
    """Mail clients and link scanners fetch URLs; a GET must never mutate."""
    client.force_login(invited_user)

    response = client.get(accept_url(invitation))

    assert response.status_code == 200
    assert not group.members.filter(pk=invited_user.pk).exists()


@pytest.mark.django_db
def test_invited_user_can_accept(
    client, default_sphere, group, invitation, invited_user
):
    client.force_login(invited_user)
    response = client.post(accept_url(invitation))

    assert response.status_code == 302
    assert group.members.filter(pk=invited_user.pk).exists()
    invitation.refresh_from_db()
    assert invitation.accepted_by == invited_user


@pytest.mark.django_db
def test_a_different_account_cannot_accept(
    client, default_sphere, group, invitation, other_user
):
    client.force_login(other_user)
    client.post(accept_url(invitation))
    assert not group.members.filter(pk=other_user.pk).exists()


@pytest.mark.django_db
def test_anonymous_cannot_accept(client, default_sphere, group, invitation):
    before = group.members.count()
    client.post(accept_url(invitation))
    assert group.members.count() == before


@pytest.mark.django_db
def test_a_token_cannot_be_reused(
    client, default_sphere, group, invitation, invited_user, other_user
):
    client.force_login(invited_user)
    client.post(accept_url(invitation))

    client.force_login(other_user)
    client.post(accept_url(invitation))
    assert not group.members.filter(pk=other_user.pk).exists()


@pytest.mark.django_db
def test_an_unknown_token_renders_a_page_rather_than_500ing(client, default_sphere):
    url = reverse(
        "calendar:group_invite_accept",
        kwargs={"token": "00000000-0000-0000-0000-000000000000"},
    )
    assert client.get(url).status_code == 200


# --- leaving and listing ----------------------------------------------------


@pytest.mark.django_db
def test_member_can_leave(client, default_sphere, group, single_user, other_user):
    """One of several members leaves straight away, and the group stays up."""
    group.members.add(other_user)
    client.force_login(single_user)
    client.post(members_url(group), {"leave": "1"})
    group.refresh_from_db()
    assert not group.members.filter(pk=single_user.pk).exists()
    assert group.members.filter(pk=other_user.pk).exists()
    assert not group.deactivated


@pytest.mark.django_db
def test_last_member_is_warned_before_leaving(
    client, default_sphere, group, single_user
):
    """
    The first click only asks.

    Leaving as the last member used to succeed silently and strand the group:
    still listed, still credited on its events, editable by nobody, and
    un-rescuable because inviting requires membership.
    """
    client.force_login(single_user)
    response = client.post(members_url(group), {"leave": "1"})

    assert response.status_code == 200
    assert "leave_confirm" in response.content.decode()
    group.refresh_from_db()
    assert group.members.filter(pk=single_user.pk).exists()
    assert not group.deactivated


@pytest.mark.django_db
def test_last_member_leaving_deactivates_the_group(
    client, default_sphere, group, single_user
):
    """Confirmed, the group is hidden rather than left ownerless."""
    client.force_login(single_user)
    client.post(members_url(group), {"leave": "1", "leave_confirm": "1"})

    group.refresh_from_db()
    assert not group.members.exists()
    assert group.deactivated


@pytest.mark.django_db
def test_deactivated_group_drops_out_of_the_listing(
    client, default_sphere, group, single_user
):
    client.force_login(single_user)
    client.post(members_url(group), {"leave": "1", "leave_confirm": "1"})

    response = client.get(reverse("calendar:group_list"))
    assert group.pk not in [g.pk for g in response.context["my_groups"]]
    assert client.get(
        reverse("calendar:group_detail", kwargs={"pk": group.pk})
    ).status_code == 404


@pytest.mark.django_db
def test_my_groups_lists_only_your_own(
    client, default_sphere, group, other_group, single_user
):
    client.force_login(single_user)
    response = client.get(reverse("calendar:group_list"))

    mine = [g.pk for g in response.context["my_groups"]]
    assert group.pk in mine
    assert other_group.pk not in mine


@pytest.mark.django_db
def test_my_groups_is_empty_when_signed_out(client, default_sphere, group):
    response = client.get(reverse("calendar:group_list"))
    assert list(response.context["my_groups"]) == []


@pytest.mark.django_db
def test_invitation_subject_is_swedish(client, default_sphere, group, single_user):
    """A new gettext string with no catalogue entry goes out in English."""
    client.force_login(single_user)
    mail.outbox = []
    client.post(members_url(group), {"email": "ny@example.org"})

    subject = mail.outbox[0].subject
    assert "Inbjudan" in subject, subject
    assert "Invitation" not in subject
