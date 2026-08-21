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


@pytest.fixture
def other_user(db):
    """A second real account, for permission boundary tests."""
    user = models.User.objects.create(email="other@example.org")
    user.set_password(SINGLE_USER_PASSWORD)
    user.save()
    return user


@pytest.fixture
def group(db, single_user):
    """A group that single_user is a member of."""
    g = models.Group.objects.create(name="Tollereds byalag")
    g.members.add(single_user)
    return g


@pytest.fixture
def other_group(db, other_user):
    """A group single_user is *not* in, for cross-group access tests."""
    g = models.Group.objects.create(name="Kvarnens vänner")
    g.members.add(other_user)
    return g
