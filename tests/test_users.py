import pytest
from django.core import mail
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
def test_user_inactive(client, default_sphere, single_user):  # noqa
    """
    Test that we never remind users about events that they created in the past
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
