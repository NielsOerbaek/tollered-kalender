from . import models


def dukop_sphere(request):
    sphere = getattr(request, "sphere") or models.Sphere.get_default_cached()
    return {
        "SPHERE": sphere,
        "SPHERES": models.Sphere.get_all_cached(),
    }
