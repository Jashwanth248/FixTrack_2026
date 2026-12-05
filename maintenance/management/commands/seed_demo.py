from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from maintenance.models import User
from maintenance.services import create_ticket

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

# Fictional, submitted demo requests give the dashboard useful content immediately.
DEMO_REQUESTS = [
    ('studentA', {'location': 'Library Room 204', 'category': 'Electrical',
                  'description': 'The classroom projector will not turn on.'}),
    ('studentB', {'location': 'Science Hall Room 110', 'category': 'Plumbing',
                  'description': 'The sink faucet keeps dripping after it is closed.'}),
    ('studentA', {'location': 'Arts Building, Room 305', 'category': 'Furniture',
                  'description': 'A classroom chair has a loose leg and needs repair.'}),
    ('studentB', {'location': 'Student Center, Room 12', 'category': 'HVAC',
                  'description': 'The room feels unusually warm during afternoon classes.'}),
    ('studentA', {'location': 'Library, Study Area B', 'category': 'Electrical',
                  'description': 'Two overhead lights are flickering near the study tables.'}),
    ('studentB', {'location': 'West Hall, Room 118', 'category': 'Other',
                  'description': 'The classroom door handle is loose and hard to turn.'}),
]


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
        users = {u.username: u for u in User.objects.filter(username__in=[a[0] for a in DEMO_ACCOUNTS])}
        for owner_name, data in DEMO_REQUESTS:
            create_ticket(users[owner_name], data)
        self.stdout.write(self.style.SUCCESS(
            f'Created five fictional demo accounts and {len(DEMO_REQUESTS)} submitted sample requests.'))
        self.stdout.write('Usernames: ' + ', '.join(name for name, _, _ in DEMO_ACCOUNTS))
        self.stdout.write(f'Password for all five accounts: the {SETTING_NAME} value in {ENV_FILE.name}.')
