"""Prepare the populated localhost presentation without rebuilding its database."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from maintenance.models import Ticket, User
from maintenance.services import busy_workers, create_ticket, update_ticket
from .seed_demo import DEMO_ACCOUNTS


# Fictional classroom credentials. This command is restricted to local settings.
DEMO_PASSWORD = 'abc123'  # nosec B105: intentional public localhost fixture
# Location, category, report, intended workflow, completion note.
SAMPLES = [
    ('Arts Room 202', 'Furniture', 'The left armrest on chair 12 is loose.', 'resolved', 'Secured the armrest and checked the adjacent chairs.'),
    ('Library Study 4', 'Electrical', 'The reading lamp flickers whenever it is switched on.', 'resolved', 'Replaced the lamp and tested the switch.'),
    ('Gym Room 102', 'Plumbing', 'The drinking fountain appears to be leaking near the drain.', 'cancelled', ''),
    ('Science Room 315', 'HVAC', 'The air vent rattles throughout the afternoon lab.', 'in_progress', ''),
    ('Music Room 106', 'Electrical', 'The ceiling lights above the piano will not turn on.', 'assigned', ''),
    ('Oak Hall 214', 'Plumbing', 'The washbasin tap drips even when fully closed.', 'submitted', ''),
    ('East Hall 108', 'Furniture', 'One leg on the front row table wobbles during class.', 'submitted', ''),
    ('Library Room 301', 'HVAC', 'The study room stays cold while nearby rooms warm up.', 'submitted', ''),
    ('Theater Lobby', 'Other', 'The closer on the lobby door slams shut after entry.', 'submitted', ''),
    ('West Lab 220', 'Electrical', 'The projector loses power halfway through lectures.', 'submitted', ''),
]


class Command(BaseCommand):
    help = 'Prepare five fixed local demo logins and ten sample maintenance requests.'

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG or set(settings.ALLOWED_HOSTS) - {'localhost', '127.0.0.1', '[::1]'}:
            raise CommandError('Use local debug settings with only loopback hosts for this demo.')
        users = {}
        for name, role, display in DEMO_ACCOUNTS:
            user, created = User.objects.get_or_create(username=name, defaults={'role': role, 'first_name': display})
            if (user.role != role or user.first_name != display or user.email or user.is_staff
                    or user.is_superuser or not user.is_active or user.groups.exists() or user.user_permissions.exists()):
                raise CommandError(f'{name} conflicts with the expected classroom account. Setup cancelled.')
            if created or not user.check_password(DEMO_PASSWORD):
                user.set_password(DEMO_PASSWORD)
                user.save(update_fields=['password'])
            users[name] = user

        added = 0
        for index, (location, category, description, target, note) in enumerate(SAMPLES):
            owner = users[('studentA', 'studentB')[index % 2]]
            if Ticket.objects.filter(owner=owner, location=location, description=description).exists():
                continue
            ticket = create_ticket(owner, dict(location=location, category=category, description=description))
            added += 1
            if target == 'cancelled':
                update_ticket(owner, ticket.pk, 'cancel', {'version': ticket.version})
            elif target != 'submitted':
                busy = busy_workers()
                worker = next((users[name] for name in ('workerA', 'workerB') if users[name].pk not in busy), None)
                if worker is None:
                    continue
                ticket = update_ticket(users['admin'], ticket.pk, 'assign', {'version': ticket.version, 'worker': worker})
                if target in ('in_progress', 'resolved'):
                    ticket = update_ticket(worker, ticket.pk, 'start', {'version': ticket.version})
                if target == 'resolved':
                    update_ticket(worker, ticket.pk, 'resolve', {'version': ticket.version, 'resolution_note': note})
        self.stdout.write(self.style.SUCCESS(f'Demo ready. Added {added} sample requests.'))
