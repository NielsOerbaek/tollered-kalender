"""
Demo content for previewing the design on an empty instance.

Creates the events shown in the "1A" artboard, dated relative to today so the
week view is always populated. Everything it creates is tagged with the marker
below, so ``--clear`` can remove it again without touching real events.

    python manage.py tollered_demo          # create
    python manage.py tollered_demo --clear  # remove

This is preview scaffolding, not fixtures — delete it before the calendar goes
into real use.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from taggit.models import Tag

from tollered.apps.calendar.models import Event
from tollered.apps.calendar.models import EventTime
from tollered.apps.calendar.models import Sphere
from tollered.apps.users.models import Group

MARKER = "[demo]"

# (day offset from today, HH, MM, duration hours, name, venue, group, tag, text)
DEMO_EVENTS = [
    (
        0,
        17,
        30,
        4,
        "Öppen bastu vid Sävelången",
        "Sävelångens badplats",
        "Tollereds byalag",
        "idrott-friluft",
        "Vedbastun är varm från 17.30 till mörkret faller. Ta med handduk. "
        "Barn gratis, vuxna 20 kr i lådan.",
    ),
    (
        0,
        19,
        0,
        2,
        "Byalagets månadsmöte",
        "Tollereds bygdegård",
        "Tollereds byalag",
        "moten",
        "På dagordningen: hastigheten genom byn, höstens arbetsdagar och "
        "bidraget till lekplatsen. Alla är välkomna, även utan medlemskap.",
    ),
    (
        1,
        18,
        0,
        3,
        "Fredagsfika och loppis i kvarnen",
        "Hillefors grynkvarn",
        "Kvarnens vänner",
        "loppis",
        "Kaffe, bulle och bord med gammalt husgeråd. Ta med eget om du vill "
        "sälja, ett bord kostar 30 kr.",
    ),
    (
        2,
        9,
        0,
        4,
        "Arbetsdag: stigen mot Nääs röjs",
        "Samling vid bygdegården",
        "Tollereds byalag",
        "arbetsdag",
        "Ta med sekatör, handskar och gärna en röjsåg. Vi bjuder på korv vid "
        "elva. Slutar senast 13.",
    ),
    (
        2,
        14,
        0,
        2,
        "Tollereds IF – Floda BoIF",
        "Kvarnvallen",
        "Tollereds IF",
        "idrott-friluft",
        "Herrar division 5. Kaffe och kaka i kiosken, fri entré.",
    ),
    (
        2,
        19,
        30,
        2,
        "Kammarmusik i Teaterladan",
        "Nääs Fabriker",
        "Nääs kammarmusikförening",
        "musik-kultur",
        "Stråkkvartett från Göteborg spelar Grieg och Sibelius. 180 kr, "
        "ungdom under 20 gratis.",
    ),
    (
        3,
        9,
        0,
        1,
        "Söndagsrunda runt Sävelången",
        "Start Kvarnvallen",
        "Tollereds IF",
        "idrott-friluft",
        "",
    ),
    (
        3,
        15,
        0,
        1,
        "Barnteater: Sagan om vargen",
        "Nääs Fabriker, Teaterladan",
        "Lerums kulturskola",
        "barn-familj",
        "Från 4 år, 40 minuter utan paus. Biljetter i dörren.",
    ),
    (
        5,
        18,
        30,
        2,
        "Studiecirkel: Sävelångens historia",
        "Tollereds bygdegård",
        "Hembygdsföreningen",
        "moten",
        "Vi går igenom gamla kartor och fotografier från sjöns stränder.",
    ),
    (
        6,
        17,
        0,
        2,
        "Odlingsträff i byträdgården",
        "Byträdgården",
        "Odlarna",
        "arbetsdag",
        "Vi skördar, rensar och planerar hösten. Ta med egen kaffekopp.",
    ),
    (
        9,
        10,
        0,
        5,
        "Bymarknad vid bygdegården",
        "Tollereds bygdegård",
        "Tollereds byalag",
        "loppis",
        "Hantverk, grönsaker, kakor och fika. Anmäl bord senast dagen innan.",
    ),
]


class Command(BaseCommand):
    help = "Create (or remove) demo events for previewing the design."

    def add_arguments(self, parser):
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Delete the demo events instead of creating them.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if options["clear"]:
            return self.clear()

        sphere = Sphere.objects.filter(default=True).first()
        if not sphere:
            self.stderr.write("No default sphere. Run tollered_seed first.")
            return

        today = timezone.localtime().date()
        created = 0

        for (
            day_offset,
            hour,
            minute,
            duration,
            name,
            venue,
            group_name,
            tag,
            text,
        ) in DEMO_EVENTS:
            if Event.objects.filter(name=name, short_description=MARKER).exists():
                continue

            group, _ = Group.objects.get_or_create(name=group_name)

            event = Event.objects.create(
                origin_sphere=sphere,
                name=name,
                short_description=MARKER,
                description=text,
                venue_name=venue,
                host=group,
                published=True,
            )
            event.spheres.add(sphere)
            # Attach the seeded Tag object, not the slug string: taggit's
            # add() matches on *name*, so passing a slug would create a second
            # tag whose own slug then gets a uniqueness suffix.
            category = Tag.objects.filter(slug=tag).first()
            if category:
                event.tags.add(category)
            else:
                self.stderr.write(
                    "No tag with slug {!r} — run tollered_seed first.".format(tag)
                )

            start = timezone.make_aware(
                timezone.datetime.combine(
                    today + timedelta(days=day_offset),
                    timezone.datetime.min.time().replace(hour=hour, minute=minute),
                )
            )
            EventTime.objects.create(
                event=event,
                start=start,
                end=start + timedelta(hours=duration),
            )
            created += 1

        self.stdout.write(
            self.style.SUCCESS(
                "Created {} demo events. Remove with: "
                "manage.py tollered_demo --clear".format(created)
            )
        )

    def clear(self):
        qs = Event.objects.filter(short_description=MARKER)
        count = qs.count()
        # Hard delete: these never should have been real rows.
        EventTime.objects.filter(event__in=qs).delete()
        qs.delete()
        self.stdout.write(self.style.SUCCESS("Removed {} demo events.".format(count)))
