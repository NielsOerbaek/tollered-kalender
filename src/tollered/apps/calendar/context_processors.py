from . import models


def tollered_sphere(request):
    sphere = getattr(request, "sphere") or models.Sphere.get_default_cached()
    return {
        "SPHERE": sphere,
        "SPHERES": models.Sphere.get_all_cached(),
    }
