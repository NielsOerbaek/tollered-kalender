"""
Idempotent first-run setup for the Tollered instance.

Creates the single sphere the site runs on, points django.contrib.sites at the
real domain, and creates the category tags the front-page filter chips expect.

Safe to run on every deploy.
"""
from django.contrib.sites.models import Site
from django.core.management.base import BaseCommand
from django.utils.text import slugify
from taggit.models import Tag

from tollered.apps.calendar.models import Sphere
from tollered.apps.calendar.templatetags.tollered_tags import get_categories


class Command(BaseCommand):
    help = "Seed the sphere, site and category tags for Tollereds kalender."

    def add_arguments(self, parser):
        parser.add_argument(
            "--domain",
            default="tollered.raakode.dk",
            help="Domain to store on the django.contrib.sites Site object.",
        )

    def handle(self, *args, **options):
        domain = options["domain"]

        site, created = Site.objects.update_or_create(
            pk=1,
            defaults={"domain": domain, "name": "Tollereds kalender"},
        )
        self.stdout.write(
            "{} site: {}".format("created" if created else "updated", site.domain)
        )

        sphere, created = Sphere.objects.get_or_create(
            slug="tollered",
            defaults={
                "name": "Tollered",
                "default": True,
                # Only one sphere exists, so there is nothing to switch between.
                "hidden_menu": True,
            },
        )
        if not created and not sphere.default:
            sphere.default = True
            sphere.save()
        self.stdout.write(
            "{} sphere: {}".format("created" if created else "kept", sphere.name)
        )

        # Upstream ships data migrations that create Everywhere / Copenhagen /
        # Aarhus. On a single-village instance those surface as a pointless
        # "which calendar?" radio on the event form and as extra feed URLs on
        # /feeds/. Remove any that carry no events; leave anything that does,
        # and say so, rather than deleting a sphere someone is using.
        for other in Sphere.objects.exclude(pk=sphere.pk):
            in_use = other.origin_events.exists() or other.event_set.exists()
            if in_use:
                self.stdout.write(
                    self.style.WARNING(
                        "  kept sphere {!r}: it still has events".format(other.name)
                    )
                )
                continue
            other.sub_spheres.clear()
            name = other.name
            other.delete()
            self.stdout.write("  removed unused sphere: {}".format(name))

        for slug, name in get_categories():
            tag, created = Tag.objects.get_or_create(
                slug=slug, defaults={"name": name}
            )
            # Keep the display name in sync if it was renamed in settings.
            if not created and tag.name != name:
                tag.name = name
                tag.save()
            self.stdout.write(
                "  {} tag: {} ({})".format(
                    "created" if created else "kept", tag.name, tag.slug
                )
            )

            # Guard against a slug drift between settings and taggit.
            if slugify(name) != slug:
                self.stdout.write(
                    self.style.WARNING(
                        "    note: taggit would slugify {!r} to {!r}, not {!r}. "
                        "Events tagged through the UI may not match this "
                        "category.".format(name, slugify(name), slug)
                    )
                )

        self.stdout.write(self.style.SUCCESS("Seed complete."))
