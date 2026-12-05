from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from maintenance.models import Ticket, User
from maintenance.services import Conflict, update_ticket
from .seed_demo import DEMO_ACCOUNTS

REQUEST_A = {'location': 'Library Room 204', 'category': 'Electrical',
             'description': 'The classroom projector will not turn on.'}
REQUEST_B = {'location': 'Science Hall Room 110', 'category': 'Plumbing',
             'description': 'The sink faucet keeps dripping after it is closed.'}
RESOLUTION_NOTE = 'Replaced the projector cable and verified the display works.'


class Command(BaseCommand):
    help = ('Put a freshly seeded database into the state at the end of the docs/DEMO.md script: '
            'requestA resolved by workerA, requestB cancelled by studentB.')

    def handle(self, *args, **options):
        names = [name for name, _, _ in DEMO_ACCOUNTS]
        users = {u.username: u for u in User.objects.filter(username__in=names)}
        if len(users) != len(names):
            raise CommandError('The demo accounts are missing. Run "python manage.py seed_demo" first.')
        req_a = Ticket.objects.filter(owner=users['studentA'], description=REQUEST_A['description']).first()
        req_b = Ticket.objects.filter(owner=users['studentB'], description=REQUEST_B['description']).first()
        if not req_a or not req_b or req_a.status != Ticket.Status.SUBMITTED or req_b.status != Ticket.Status.SUBMITTED:
            raise CommandError('Expected the untouched seeded projector and sink requests. Reset the demo database first.')
        with transaction.atomic():
            req_a, req_b = self.play_script(users, req_a, req_b)
        self.stdout.write(self.style.SUCCESS('Database is now in the end-of-demo state.'))
        self.stdout.write(f'  FT-{req_a.pk:04d} {req_a.location}: Resolved by Worker A (studentA, workerA, admin can view)')
        self.stdout.write(f'  FT-{req_b.pk:04d} {req_b.location}: Cancelled by Student B (studentB, workerB, admin can view)')

    def play_script(self, u, req_a, req_b):
        """The docs/DEMO.md steps, through the same services the web pages use."""
        def act(user, ticket, action, **data):
            return update_ticket(user, ticket.pk, action, {'version': ticket.version, **data})

        req_a = act(u['admin'], req_a, 'assign', worker=u['workerA'])        # step 2
        req_a = act(u['workerA'], req_a, 'start')                            # step 3
        try:                                                                  # step 5: refused, no change
            act(u['admin'], req_b, 'assign', worker=u['workerA'])
        except Conflict:
            pass
        else:
            raise CommandError('Expected workerA to be busy; the busy-worker rule did not apply.')
        req_b = act(u['admin'], req_b, 'assign', worker=u['workerB'])
        req_a = act(u['workerA'], req_a, 'resolve', resolution_note=RESOLUTION_NOTE)  # step 7
        req_b = act(u['studentB'], req_b, 'cancel')                           # step 8
        return req_a, req_b
