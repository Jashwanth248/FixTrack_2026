"""Verify upgrade of a populated database preserves historical data."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class AuditMigrationTests(TransactionTestCase):
    def test_existing_tickets_and_history_survive_role_column(self):
        old = [('maintenance', '0002_ticket_cancelled_status')]
        new = [('maintenance', '0003_history_actor_role')]
        executor = MigrationExecutor(connection)
        executor.migrate(old)
        try:
            apps = executor.loader.project_state(old).apps
            user = apps.get_model('maintenance', 'User').objects.create(username='legacy', role='requester')
            ticket = apps.get_model('maintenance', 'Ticket').objects.create(
                owner_id=user.pk, location='Legacy custom room', category='Other', description='Old saved report')
            event = apps.get_model('maintenance', 'History').objects.create(
                ticket_id=ticket.pk, actor_id=user.pk, action='Submitted', changes={'status': {'new': 'submitted'}})
            executor = MigrationExecutor(connection)
            executor.migrate(new)
            apps = executor.loader.project_state(new).apps
            self.assertEqual(apps.get_model('maintenance', 'Ticket').objects.get(pk=ticket.pk).location,
                             'Legacy custom room')
            saved = apps.get_model('maintenance', 'History').objects.get(pk=event.pk)
            self.assertEqual(saved.actor_role, '')
            self.assertEqual(saved.changes, {'status': {'new': 'submitted'}})
        finally:
            MigrationExecutor(connection).migrate(new)
