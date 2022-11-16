import pytest
from django.conf import settings
from django.core import mail
from django.shortcuts import resolve_url
from django.urls.base import reverse
from dukop.apps.users import models

from .fixtures_calendar import default_sphere  # noqa
from .fixtures_users import single_user  # noqa


@pytest.mark.django_db()
def test_user_login_email(client, default_sphere, single_user):  # noqa
    """
    Test that we never remind users about events that they created in the past
    """

    # https://dev.to/jagracey/hacking-github-s-auth-with-unicode-s-turkish-dotless-i-460n
    user = models.User.objects.create_user(email="John@Github.com")
    user.is_active = True  # The user is active by default
    user.save()
    data = {}
    mail.outbox = []

    # Assert that it works with a correct email
    response = client.get(reverse("users:login"))
    data["csrf_token"] = response.context["csrf_token"]
    data["email"] = "John@Github.com"
    response = client.post(reverse("users:login"), data=data)
    assert response.status_code == 302
    assert len(mail.outbox) == 1

    data = {}
    mail.outbox = []
    # Assert that it does not work with the attacker email
    response = client.get(reverse("users:login"))
    data["csrf_token"] = response.context["csrf_token"]
    data["email"] = "John@Gıthub.com"
    response = client.post(reverse("users:login"), data=data)
    assert response.status_code == 302
    assert len(mail.outbox) == 0


@pytest.mark.django_db()
def test_user_login_case_insensitive(client, default_sphere, single_user):  # noqa
    """
    Test that login functions are not sensitive to email case
    """

    test_password = "testTestTEST"

    user = models.User.objects.create_user(
        email="John@Github.com", password=test_password
    )
    user.is_active = True  # The user is active by default
    user.save()

    # Assert that logging in with a lower-case variant works
    data = {}
    mail.outbox = []
    response = client.get(reverse("users:login"))
    data["csrf_token"] = response.context["csrf_token"]
    data["email"] = "john@github.com"
    response = client.post(reverse("users:login"), data=data)
    assert response.status_code == 302
    assert len(mail.outbox) == 1

    # Assert that logging in with an upper-case variant works
    data = {}
    mail.outbox = []
    response = client.get(reverse("users:login"))
    data["csrf_token"] = response.context["csrf_token"]
    data["email"] = "JOHN@github.com"
    response = client.post(reverse("users:login"), data=data)
    assert response.status_code == 302
    assert len(mail.outbox) == 1

    # Assert that password-login works
    response = client.get(reverse("users:login_password"))
    data["csrf_token"] = response.context["csrf_token"]
    data["username"] = "JOHN@github.com"
    data["password"] = test_password
    response = client.post(reverse("users:login_password"), data=data)
    assert response.status_code == 302
    assert response["Location"] == resolve_url(settings.LOGIN_REDIRECT_URL)


@pytest.mark.django_db()
def test_user_inactive(client, default_sphere, single_user):  # noqa
    """
    Test that inactive users cannot login
    """

    # https://dev.to/jagracey/hacking-github-s-auth-with-unicode-s-turkish-dotless-i-460n
    user = models.User.objects.create_user(email="John@Github.com")
    user.is_active = False  # The user is active by default
    user.save()
    data = {}
    mail.outbox = []

    # Assert that it works with a correct email
    response = client.get(reverse("users:login"))
    data["csrf_token"] = response.context["csrf_token"]
    data["email"] = "John@Github.com"
    response = client.post(reverse("users:login"), data=data)
    assert response.status_code == 302
    assert len(mail.outbox) == 0

    # https://dev.to/jagracey/hacking-github-s-auth-with-unicode-s-turkish-dotless-i-460n
    user.is_active = True  # The user is active by default
    user.save()
    data = {}
    mail.outbox = []

    # Assert that it works with a correct email
    response = client.get(reverse("users:login"))
    data["csrf_token"] = response.context["csrf_token"]
    data["email"] = "John@Github.com"
    response = client.post(reverse("users:login"), data=data)
    assert response.status_code == 302
    assert len(mail.outbox) == 1
