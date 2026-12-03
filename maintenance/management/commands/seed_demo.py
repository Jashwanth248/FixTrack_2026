import os
import secrets
from django.core.management.base import BaseCommand, CommandError
from maintenance.models import User

# The five accounts used by the role-permission demo (docs/DEMO.md).
DEMO_ACCOUNTS = [
    ('studentA', 'requester', 'Student A'),
    ('studentB', 'requester', 'Student B'),
    ('admin', 'administrator', 'Admin'),
    ('workerA', 'worker', 'Worker A'),
    ('workerB', 'worker', 'Worker B'),
]


class Command(BaseCommand):
    help = 'Create the five fictional demo accounts once. Never resets existing accounts or records.'

    def handle(self, *args, **options):
        if User.objects.exists():
            raise CommandError('Accounts already exist. Seed skipped to protect existing work. '
                               'See docs/DEMO.md for a fresh demo.')
        password = os.environ.get('FIXTRACK_DEMO_PASSWORD') or secrets.token_urlsafe(12)
        if len(password) < 12:
            raise CommandError('Use a demo password of at least 12 characters.')
        for username, role, display in DEMO_ACCOUNTS:
            User.objects.create_user(username=username, password=password, role=role, first_name=display)
        # No sample requests: the demo starts from an empty board so both workers begin free.
        self.stdout.write(self.style.SUCCESS('Created five fictional demo accounts. No requests yet.'))
        self.stdout.write('Usernames: ' + ', '.join(name for name, _, _ in DEMO_ACCOUNTS))
        self.stdout.write('Local demo password for these accounts: ' + password)
        self.stdout.write('Keep this password locally. Do not publish it or use real campus data.')
