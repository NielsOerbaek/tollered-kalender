"""
The profile page.

Spec:
  - Requires a login.
  - Saves name and bio; the bio is capped in the form with a message rather
    than truncated, because max_length on a TextField is not enforced by the
    database.
  - The welcome variant renders when arriving from email verification.
  - Saving it hands the new account on to the walkthrough rather than back to
    the form, unless they had somewhere to be already.
  - The bio appears on an event page when the person is shown as its host.
"""

import pytest
from django.urls import reverse


@pytest.mark.django_db
def test_profile_requires_login(client, default_sphere):
    response = client.get(reverse("users:update"))
    assert response.status_code == 302
    assert reverse("users:login") in response["Location"]


@pytest.mark.django_db
def test_profile_saves_name_and_bio(client, default_sphere, single_user):
    client.force_login(single_user)

    response = client.post(
        reverse("users:update"),
        {"nick": "Nils i Tollered", "bio": "Bor vid kvarnen.", "language_code": "sv"},
    )

    assert response.status_code == 302
    single_user.refresh_from_db()
    assert single_user.nick == "Nils i Tollered"
    assert single_user.bio == "Bor vid kvarnen."


@pytest.mark.django_db
def test_bio_is_optional(client, default_sphere, single_user):
    client.force_login(single_user)
    response = client.post(
        reverse("users:update"),
        {"nick": "Nils", "bio": "", "language_code": "sv"},
    )
    assert response.status_code == 302
    single_user.refresh_from_db()
    assert single_user.bio == ""


@pytest.mark.django_db
def test_an_overlong_bio_is_rejected_not_truncated(client, default_sphere, single_user):
    client.force_login(single_user)

    response = client.post(
        reverse("users:update"),
        {"nick": "Nils", "bio": "y" * 450, "language_code": "sv"},
    )

    assert response.status_code == 200, "should redisplay with an error"
    single_user.refresh_from_db()
    assert single_user.bio == "", "nothing should be silently saved"


@pytest.mark.django_db
def test_a_bio_at_the_limit_is_accepted(client, default_sphere, single_user):
    client.force_login(single_user)
    response = client.post(
        reverse("users:update"),
        {"nick": "Nils", "bio": "y" * 400, "language_code": "sv"},
    )
    assert response.status_code == 302
    single_user.refresh_from_db()
    assert len(single_user.bio) == 400


@pytest.mark.django_db
def test_welcome_variant_renders(client, default_sphere, single_user):
    client.force_login(single_user)
    response = client.get(reverse("users:update") + "?valkommen=1")
    assert response.context["is_welcome"] is True
    assert "Välkommen" in response.content.decode()


@pytest.mark.django_db
def test_normal_variant_is_not_the_welcome_one(client, default_sphere, single_user):
    client.force_login(single_user)
    response = client.get(reverse("users:update"))
    assert response.context["is_welcome"] is False


@pytest.mark.django_db
def test_the_welcome_form_carries_its_flag(client, default_sphere, single_user):
    """Without the hidden field the POST cannot tell it came from signup."""
    client.force_login(single_user)
    response = client.get(reverse("users:update") + "?valkommen=1")
    assert 'name="valkommen" value="1"' in response.content.decode()


@pytest.mark.django_db
def test_the_ordinary_form_does_not(client, default_sphere, single_user):
    client.force_login(single_user)
    response = client.get(reverse("users:update"))
    assert 'name="valkommen"' not in response.content.decode()


@pytest.mark.django_db
def test_saving_the_welcome_profile_leads_to_the_walkthrough(
    client, default_sphere, single_user
):
    client.force_login(single_user)

    response = client.post(
        reverse("users:update"),
        {"nick": "Nils", "bio": "", "language_code": "sv", "valkommen": "1"},
    )

    assert response.status_code == 302
    assert response["Location"] == reverse("users:welcome")


@pytest.mark.django_db
def test_an_ordinary_save_stays_on_the_profile(client, default_sphere, single_user):
    client.force_login(single_user)

    response = client.post(
        reverse("users:update"),
        {"nick": "Nils", "bio": "", "language_code": "sv"},
    )

    assert response["Location"] == reverse("users:update")


@pytest.mark.django_db
def test_somewhere_to_be_still_wins_over_the_walkthrough(
    client, default_sphere, single_user
):
    """Diverted mid-journey — say, on the way to posting an event — they get
    sent on to where they were going, not to the explainer."""
    client.force_login(single_user)

    response = client.post(
        reverse("users:update"),
        {
            "nick": "Nils",
            "bio": "",
            "language_code": "sv",
            "valkommen": "1",
            "next": reverse("calendar:event_create"),
        },
    )

    assert response["Location"] == reverse("calendar:event_create")


@pytest.mark.django_db
def test_the_walkthrough_requires_a_login(client, default_sphere):
    response = client.get(reverse("users:welcome"))
    assert response.status_code == 302
    assert reverse("users:login") in response["Location"]


@pytest.mark.django_db
def test_the_walkthrough_covers_what_the_new_user_was_promised(
    client, default_sphere, single_user
):
    """Issue #7: what the calendar is, how to post, and groups and places."""
    client.force_login(single_user)
    body = client.get(reverse("users:welcome")).content.decode()

    assert "Grupper" in body
    assert "Platser" in body
    assert reverse("calendar:event_create") in body
    assert reverse("calendar:group_list") in body
    assert reverse("calendar:location_list") in body


@pytest.mark.django_db
def test_bio_shows_on_an_event_page(
    client, default_sphere, event_factory, single_user, categories
):
    single_user.nick = "Nils"
    single_user.bio = "Bor vid kvarnen sedan 1998."
    single_user.save()

    event = event_factory(name="Fikakväll", owner_user=single_user)
    event.display_owner_user = True
    event.save()

    response = client.get(reverse("calendar:event_detail", kwargs={"pk": event.pk}))

    body = response.content.decode()
    assert "Nils" in body
    assert "Bor vid kvarnen sedan 1998." in body


@pytest.mark.django_db
def test_no_bio_means_no_empty_block(
    client, default_sphere, event_factory, single_user, categories
):
    single_user.nick = "Nils"
    single_user.bio = ""
    single_user.save()

    event = event_factory(name="Utan bio", owner_user=single_user)
    event.display_owner_user = True
    event.save()

    response = client.get(reverse("calendar:event_detail", kwargs={"pk": event.pk}))
    assert "organiser-bio" not in response.content.decode()
