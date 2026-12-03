from django.conf import settings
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
# The shared demo password lives in this git-ignored file, never in the repository (SRS NFR-06).
ENV_FILE = settings.BASE_DIR / '.env'
SETTING_NAME = 'FIXTRACK_DEMO_PASSWORD'


def read_demo_password(path):
    """Return FIXTRACK_DEMO_PASSWORD from a KEY=VALUE .env file, or None if it is missing or empty."""
    try:
        lines = path.read_text(encoding='utf-8-sig').splitlines()
    except FileNotFoundError:
        return None
    for line in lines:
        key, sep, value = line.strip().partition('=')
        if sep and key.strip() == SETTING_NAME:
            return value.strip().strip('"\'') or None
    return None


class Command(BaseCommand):
    help = 'Create the five fictional demo accounts once. Never resets existing accounts or records.'

    def handle(self, *args, **options):
        if User.objects.exists():
            raise CommandError('Accounts already exist. Seed skipped to protect existing work. '
                               'See docs/DEMO.md for a fresh demo.')
        password = read_demo_password(ENV_FILE)
        if not password:
            raise CommandError(f'No demo password found. Create {ENV_FILE.name} in the project folder '
                               f'containing the line {SETTING_NAME}=<team demo password>. See docs/DEMO.md.')
        for username, role, display in DEMO_ACCOUNTS:
            User.objects.create_user(username=username, password=password, role=role, first_name=display)
        # No sample requests: the demo starts from an empty board so both workers begin free.
        self.stdout.write(self.style.SUCCESS('Created five fictional demo accounts. No requests yet.'))
        self.stdout.write('Usernames: ' + ', '.join(name for name, _, _ in DEMO_ACCOUNTS))
        self.stdout.write(f'Password for all five accounts: the {SETTING_NAME} value in {ENV_FILE.name}.')
