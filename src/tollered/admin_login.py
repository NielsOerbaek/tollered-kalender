"""
Send the admin's login page to the calendar's own sign-in.

The admin ships a username+password form, but this site has no passwords to
speak of: people sign in with a one-time code emailed to them, and
UserManager.create_user() gives every account an unusable password. The result
was an admin nobody could reach -- the only superuser had an unusable password
too, so /admin/login/ could not be satisfied by anyone.

Rather than issue admin-only passwords (a second credential to manage, on a
site whose whole point is not having one), point that page at the normal login
and let the existing email-code flow do the work. AdminSite.has_permission()
only asks whether the session's user is active and staff, so a session created
by the email code is accepted once the user is marked staff.
"""
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext as _


def admin_login(request, extra_context=None):
    next_url = request.GET.get("next") or reverse("admin:index")

    if request.user.is_authenticated and not request.user.is_staff:
        # Signed in, but not an admin. Saying so beats bouncing them back to a
        # login form they have already satisfied.
        messages.error(
            request,
            _(
                "Du är inloggad som %(email)s, men det kontot har inte "
                "administratörsbehörighet."
            )
            % {"email": request.user.email},
        )
        return redirect("calendar:index")

    return redirect_to_login(next_url, reverse("users:login"), "next")
