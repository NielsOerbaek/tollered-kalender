from . import models


def sphere_middleware(get_response):
    """
    Resolves the active sphere for this request.

    Upstream wrote the sphere id back into the session on *every* request,
    which created a session — and therefore a `sessionid` cookie — for every
    anonymous reader, including on pages with no forms and no login. With a
    single sphere the value never changes, so writing it back only when it
    actually differs means a visitor who just reads the calendar is never
    given a cookie at all.
    """

    def middleware(request):
        request.sphere = models.Sphere.get_by_id_or_default_cached(
            sphere_id=request.session.get("tollered_sphere", None)
        )
        # Only touch the session when the value would change. Reading
        # request.session does not create one; assigning to it does.
        if request.session.get("tollered_sphere") != request.sphere.id:
            # An empty session that has never been saved has no key yet —
            # don't start one just to record the default sphere.
            if request.session.session_key or request.session.get("tollered_sphere"):
                request.session["tollered_sphere"] = request.sphere.id
        return get_response(request)

    return middleware
