import pytest
from django.core.management import call_command


@pytest.mark.django_db()
def test_landing_page(client, default_sphere):
    # No language prefix: the site ships one language and urls.py sets
    # prefix_default_language=False, so /en/ is gone.
    response = client.get("/")
    assert response.status_code == 200


@pytest.mark.django_db()
def test_about_page(client):
    response = client.get("/news/about/")
    assert response.status_code == 200


@pytest.mark.skip(
    "Wikipedia robot policy disallowing this, but we did set the user-agent: https://wikitech.wikimedia.org/wiki/Robot_policy"
)
@pytest.mark.django_db()
def test_fixtures(client):
    """
    Test event creation by calling our fixture management command
    """
    call_command("calendar_fixtures", local_image=True)
