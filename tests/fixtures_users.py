import pytest
from tollered.apps.users import models
from ninja.testing import TestClient

SINGLE_USER_PASSWORD = "lalalalalalalala"


@pytest.fixture
def single_user(db):
    user = models.User.objects.create(email="test@example.org", is_staff=True)
    user.set_password(SINGLE_USER_PASSWORD)
    user.save()
    location = models.Location.objects.create(name="Test")
    location.members.add(user)
    return user


@pytest.fixture
def single_user_api_token(db, single_user):
    return models.UserApiToken.objects.create(user=single_user)


@pytest.fixture
def ninja_client():
    # router = Router()
    from tollered.apps.api.views import api

    return TestClient(api.default_router)
