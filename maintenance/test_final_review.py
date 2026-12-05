"""Regression checks for final-review location and audit requirements."""
from django.db import connection
from django.test.utils import CaptureQueriesContext
from .test_srs_acceptance import SrsTestCase
from .locations import LOCATION_CHOICES
from .models import History, Ticket, User
from .services import update_ticket


class FinalReviewTests(SrsTestCase):
    def test_location_allowlist_rejects_unknown_and_whitespace_without_writes(self):
        existing = self.new_ticket()
        before = self.snapshot(existing)
        client = self.as_user(self.req_a)
        for location in ('Unknown room', ' Library Room 204 ', '', '<script>alert(1)</script>'):
            response = client.post('/requests/new/', {**self.report, 'location': location})
            self.assertEqual(response.status_code, 400)
            self.assertIn('location', response.context['form'].errors)
            self.assertEqual((Ticket.objects.count(), History.objects.count()), (1, 1))
            self.assertEqual(self.snapshot(existing), before)
        for location, _ in LOCATION_CHOICES:
            self.assertEqual(client.post('/requests/new/', {**self.report, 'location': location}).status_code, 302)

    def test_location_filters_combine_preserve_paging_and_authorization(self):
        for _ in range(21):
            self.new_ticket()
        self.new_ticket(self.req_b)
        self.new_ticket(location=LOCATION_CHOICES[1][0])
        query = {'location': self.report['location'], 'status': 'submitted',
                 'category': 'Electrical', 'priority': 'Medium'}
        client = self.as_user(self.req_a)
        first = client.get('/', query)
        self.assertEqual(first.context['page'].paginator.count, 21)
        self.assertContains(first, 'location=Library+Room+204')
        second = client.get('/', {**query, 'page': 2})
        self.assertEqual(len(second.context['page']), 1)
        self.assertTrue(all(t.owner_id == self.req_a.pk for t in second.context['page']))
        self.assertEqual(self.as_user(self.req_b).get('/', query).context['page'].paginator.count, 1)
        self.assertEqual(self.as_user(self.worker_b).get('/', query).context['page'].paginator.count, 0)
        self.assertContains(client.get('/', {**query, 'category': 'HVAC'}), 'No matching requests')
        for key in query:
            self.assertEqual(client.get('/', {**query, key: 'invalid'}).status_code, 400)

    def test_role_snapshots_survive_role_change_and_names_survive_rename(self):
        ticket = self.drive(self.new_ticket(), 'resolved')
        self.assertEqual(list(ticket.history.values_list('actor_role', flat=True)),
                         ['requester', 'administrator', 'worker', 'worker'])
        cancelled = self.drive(self.new_ticket(), 'cancelled')
        self.assertEqual(cancelled.history.last().actor_role, 'requester')
        User.objects.filter(pk=self.admin.pk).update(role='worker')
        User.objects.filter(pk=self.worker_a.pk).update(first_name='Renamed')
        history = self.timeline(self.view(self.req_a, ticket))
        self.assertIn('Administrator', history)
        self.assertIn('Worker A', history)
        self.assertIn('Maintenance worker', history)

    def test_latest_activity_is_scoped_and_query_count_does_not_grow_per_row(self):
        ticket = self.drive(self.new_ticket(), 'assigned')
        for viewer in (self.req_a, self.admin, self.worker_a):
            row = list(self.as_user(viewer).get('/').context['page'])[0]
            self.assertEqual((row.last_action, row.last_role_label), ('Worker assigned', 'Administrator'))
        self.assertEqual(len(self.as_user(self.req_b).get('/').context['page']), 0)
        client = self.as_user(self.req_a)
        with CaptureQueriesContext(connection) as single:
            client.get('/')
        for _ in range(19):
            self.new_ticket()
        with CaptureQueriesContext(connection) as many:
            client.get('/')
        self.assertEqual(len(single), len(many))
        ticket.history.all().delete()
        self.assertContains(client.get('/'), 'No recorded activity')

    def test_legacy_history_has_honest_role_label_and_worker_names(self):
        ticket = self.drive(self.new_ticket(), 'assigned')
        ticket.history.update(actor_role='')
        event = ticket.history.last()
        event.changes = {'worker_id': {'old': None, 'new': self.worker_a.pk}}
        event.save()
        history = self.timeline(self.view(self.req_a, ticket))
        self.assertIn('Role not recorded', history)
        self.assertIn('Worker A', history)
        self.assertIn('Unassigned', history)

    def test_reassignment_preserves_previous_worker_display(self):
        ticket = self.drive(self.new_ticket(), 'assigned')
        update_ticket(self.admin, ticket.pk, 'assign', {'worker': self.worker_b, 'version': ticket.version})
        history = self.timeline(self.view(self.req_a, ticket))
        self.assertIn('Worker A → Worker B', history)
