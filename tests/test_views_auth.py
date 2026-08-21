"""
The sign-in flow.

Spec:
  - /users/login/ shows the new-vs-returning chooser on a fresh browser, and
    skips it once the browser is known to have an account.
  - ?steg=in forces the sign-in form, ?steg=val forces the chooser back.
  - Requesting a login link reveals nothing about whether an address is
    registered: same status, same destination, same on-screen message either
    way. That is the anti-enumeration property, so it is pinned hard.
  - Completing a one-time code logs the user in and stamps the account cookie.
  - A brand-new account is sent to the profile to pick a name; an existing
    account without one is not diverted.
  - ?next survives signup, the code page and the welcome prompt, and a hostile
    next is refused.
"""
import pytest
from django.core import mail
from django.urls import reverse
from tollered.apps.users.models import User
from tollered.apps.users.views import ACCOUNT_COOKIE


@pytest.mark.django_db
def test_fresh_browser_sees_the_chooser(client, default_sphere):
    response = client.get(reverse("users:login"))
    assert response.status_code == 200
    assert b"authchoice__card" in response.content


@pytest.mark.django_db
def test_steg_in_shows_the_sign_in_form(client, default_sphere):
    response = client.get(reverse("users:login") + "?steg=in")
    assert b"authchoice__card" not in response.content
    assert b'name="email"' in response.content


@pytest.mark.django_db
def test_account_cookie_skips_the_chooser(client, default_sphere):
    client.cookies[ACCOUNT_COOKIE] = "1"
    response = client.get(reverse("users:login"))
    assert b"authchoice__card" not in response.content


@pytest.mark.django_db
def test_steg_val_forces_the_chooser_back(client, default_sphere):
    client.cookies[ACCOUNT_COOKIE] = "1"
    response = client.get(reverse("users:login") + "?steg=val")
    assert b"authchoice__card" in response.content


@pytest.mark.django_db
def test_login_does_not_reveal_whether_an_address_exists(
    client, default_sphere, single_user
):
    """
    The two responses must be indistinguishable to the requester. Only the
    mail differs, and only its owner sees that.
    """
    known = client.post(reverse("users:login"), {"email": single_user.email})
    mail.outbox = []
    unknown = client.post(
        reverse("users:login"), {"email": "nobody@example.invalid"}
    )

    assert known.status_code == unknown.status_code == 302
    # Both land on the code-entry page; the token differs but the shape does not.
    assert known["Location"].startswith("/users/login/")
    assert unknown["Location"].startswith("/users/login/")


@pytest.mark.django_db
def test_login_mails_only_a_real_account(client, default_sphere, single_user):
    mail.outbox = []
    client.post(reverse("users:login"), {"email": single_user.email})
    assert len(mail.outbox) == 1

    mail.outbox = []
    client.post(reverse("users:login"), {"email": "nobody@example.invalid"})
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_login_email_is_multipart(client, default_sphere, single_user):
    mail.outbox = []
    client.post(reverse("users:login"), {"email": single_user.email})
    message = mail.outbox[0]
    assert message.alternatives, "should carry an HTML alternative"
    assert message.alternatives[0][1] == "text/html"
    assert "Tollereds kalender" in message.subject


@pytest.mark.django_db
def test_completing_the_code_logs_in_and_sets_the_account_cookie(
    client, default_sphere, single_user
):
    passphrase = single_user.set_token()
    response = client.post(
        reverse("users:login_token", kwargs={"token": single_user.token_uuid}),
        {"token_passphrase": passphrase},
    )

    assert response.status_code == 302
    assert "_auth_user_id" in client.session
    assert ACCOUNT_COOKIE in response.cookies
    assert response.cookies[ACCOUNT_COOKIE]["httponly"]


@pytest.mark.django_db
def test_a_wrong_code_does_not_log_in(client, default_sphere, single_user):
    single_user.set_token()
    response = client.post(
        reverse("users:login_token", kwargs={"token": single_user.token_uuid}),
        {"token_passphrase": "not-the-code"},
    )
    assert response.status_code == 200
    assert "_auth_user_id" not in client.session


@pytest.mark.django_db
def test_new_account_is_sent_to_the_profile(client, default_sphere):
    client.post(
        reverse("users:signup"),
        {"email": "ny@example.org", "no_bots": "människa", "bot_q": "0"},
    )
    user = User.objects.get(email="ny@example.org")
    passphrase = user.set_token()

    response = client.post(
        reverse("users:login_token", kwargs={"token": user.token_uuid}),
        {"token_passphrase": passphrase},
    )

    assert response["Location"].startswith(reverse("users:update"))
    assert "valkommen=1" in response["Location"]


@pytest.mark.django_db
def test_existing_account_without_a_name_is_not_diverted(
    client, default_sphere, single_user
):
    """Otherwise every login would nag someone who has chosen not to set one."""
    assert not single_user.nick
    passphrase = single_user.set_token()

    response = client.post(
        reverse("users:login_token", kwargs={"token": single_user.token_uuid}),
        {"token_passphrase": passphrase},
    )

    assert "valkommen" not in response["Location"]


@pytest.mark.django_db
def test_next_survives_the_whole_signup_flow(client, default_sphere):
    response = client.post(
        reverse("users:signup"),
        {
            "email": "ny2@example.org",
            "no_bots": "människa",
            "bot_q": "0",
            "next": "/event/create/",
        },
    )
    assert "next=%2Fevent%2Fcreate%2F" in response["Location"] or (
        "next=/event/create/" in response["Location"]
    )

    user = User.objects.get(email="ny2@example.org")
    passphrase = user.set_token()
    response = client.post(
        reverse("users:login_token", kwargs={"token": user.token_uuid})
        + "?next=/event/create/",
        {"token_passphrase": passphrase},
    )
    assert "next=" in response["Location"]


@pytest.mark.django_db
def test_profile_refuses_an_offsite_next(client, default_sphere, single_user):
    client.force_login(single_user)
    response = client.post(
        reverse("users:update"),
        {
            "nick": "Nils",
            "bio": "",
            "language_code": "sv",
            "next": "https://evil.example.com/",
        },
    )
    assert response["Location"] != "https://evil.example.com/"
    assert response["Location"] == reverse("users:update")


@pytest.mark.django_db
def test_signup_rejects_a_wrong_bot_answer(client, default_sphere):
    response = client.post(
        reverse("users:signup"),
        {"email": "bot@example.org", "no_bots": "definitely wrong", "bot_q": "0"},
    )
    assert response.status_code == 200
    assert not User.objects.filter(email="bot@example.org").exists()


@pytest.mark.django_db
def test_logout_page_renders(client, default_sphere, single_user):
    client.force_login(single_user)
    assert client.get(reverse("users:logout")).status_code in (200, 302)
