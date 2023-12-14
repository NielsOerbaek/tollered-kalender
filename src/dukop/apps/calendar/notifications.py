"""
These are django-nyt notification keys for calendar events.

Keys have the type "event/<action>" or "event/sphere/<sphere-id>/<action>".

For instance, if a new event is published, we can have the following notification events:

event/published <= general notification for someone that receives ALL notifications
event/sphere/<sphere-id>/published <= someone subscribing to ALL

This means that the same action "published" can fire several event keys at once.
Each key might have several subscribers. The way that this can be handled nicely by django_nyt
is if either the email templates are the same (then notifications will be added to the same email)
or if the user simply only subscribes to one of the notification types.
"""

NOTIFICATION_EVENT_PUBLISHED = "event/published"
NOTIFICATION_EVENT_UNLISTED = "event/unlisted"

NOTIFICATION_EVENT_SPHERE_ADMIN_PUBLISHED = "event/sphere/{sphere_id}/admin/published/"
NOTIFICATION_EVENT_SPHERE_ADMIN_UNLISTED = "event/sphere/{sphere_id}/admin/unlisted/"
