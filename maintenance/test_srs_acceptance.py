"""SRS v2.0 functional tests TC-01 to TC-25 and the NFR-13 cache check.

Each test is named after its STP test ID (SQAP 5.1) and checks the pass condition in STP 7.5.
"Unchanged" means status, priority, worker, version, note, update time and history are identical
before and after (STP 7.5), so a test checks the effect, not only the status code (SQAP 7.7.1).

Parts of a requirement that are not built yet are written as real tests and marked
@expectedFailure with the gap named above them. They run on every build, never count as a pass
(SQAP 7.8), and turn into an "unexpected success" failure once the feature exists, so the marker
must then be removed.
"""
import re
from datetime import timedelta
from unittest import expectedFailure
from unittest.mock import patch

from django.db import DatabaseError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import History, Ticket, User
from .services import create_ticket, update_ticket

NOT_ALLOWED = 'This action is not allowed in the current status.'
STALE = 'This request changed. Reload the page before trying again.'
DENIED = 'You do not have access to this request or action.'
PASSWORD = 'test-only-password'


class SrsTestCase(TestCase):
    """Fixtures from SRS 4.1: requester A/B, one administrator, worker A/B (+C), one inactive account."""

    @classmethod
    def setUpTestData(cls):
        def make(username, role, name, active=True):
            return User.objects.create_user(username=username, password=PASSWORD, role=role,
                                            first_name=name, is_active=active)
        cls.req_a = make('studentA', 'requester', 'Student A')
        cls.req_b = make('studentB', 'requester', 'Student B')
        cls.admin = make('admin', 'administrator', 'Admin')
        cls.worker_a = make('workerA', 'worker', 'Worker A')
        cls.worker_b = make('workerB', 'worker', 'Worker B')
        cls.worker_c = make('workerC', 'worker', 'Worker C')
        cls.inactive = make('inactive', 'worker', 'Inactive Worker', active=False)

    report = {'location': 'Library Room 204', 'category': 'Electrical',
              'description': 'The classroom projector will not turn on.'}
    note = 'Replaced the projector cable and verified the display works.'

    # Setup goes through the services directly; the action under test goes through HTTP.
    def new_ticket(self, owner=None, **fields):
        return create_ticket(owner or self.req_a, {**self.report, **fields})

    def drive(self, ticket, state, worker=None):
        """Move a Submitted ticket to `state` using the real workflow services."""
        worker = worker or self.worker_a
        if state == 'submitted':
            return ticket
        t = update_ticket(self.admin, ticket.pk, 'assign', {'worker': worker, 'version': ticket.version})
        if state == 'cancelled':
            return update_ticket(t.owner, t.pk, 'cancel', {'version': t.version})
        if state in ('in_progress', 'resolved'):
            t = update_ticket(worker, t.pk, 'start', {'version': t.version})
        if state == 'resolved':
            t = update_ticket(worker, t.pk, 'resolve', {'version': t.version, 'resolution_note': self.note})
        return t

    def as_user(self, user):
        client = Client()
        client.force_login(user)
        return client

    def act(self, user, ticket, action, version=None, **data):
        ticket.refresh_from_db()
        return self.as_user(user).post(reverse('action', args=[ticket.pk, action]),
                                       {'version': ticket.version if version is None else version, **data})

    def view(self, user, ticket):
        return self.as_user(user).get(reverse('detail', args=[ticket.pk]))

    def snapshot(self, ticket):
        ticket.refresh_from_db()
        return (ticket.status, ticket.priority, ticket.worker_id, ticket.version, ticket.resolution_note,
                ticket.updated_at, ticket.history.count())

    @staticmethod
    def timeline(response):
        """HTML of the request history list, so role/name checks don't match the page header."""
        match = re.search(r'<ol class="timeline">(.*?)</ol>', response.content.decode(), re.S)
        return match.group(1) if match else ''


class AuthenticationTests(SrsTestCase):
    def test_tc01_each_active_role_signs_in_to_its_dashboard(self):
        for user, heading in [(self.req_a, 'Your maintenance requests'), (self.admin, 'Maintenance overview'),
                              (self.worker_a, 'Your work queue')]:
            client = Client()
            response = client.post('/login/', {'username': user.username, 'password': PASSWORD})
            self.assertRedirects(response, '/')
            self.assertEqual(int(client.session['_auth_user_id']), user.pk)
            self.assertContains(client.get('/'), heading)

    def test_tc02_bad_credentials_get_one_generic_message_and_no_session(self):
        for username, password in [('studentA', 'wrong-password'), ('nobody', PASSWORD), ('inactive', PASSWORD)]:
            client = Client()
            response = client.post('/login/', {'username': username, 'password': password})
            self.assertContains(response, 'Invalid username or password', status_code=200)
            self.assertNotIn('_auth_user_id', client.session)

    def test_tc03_no_session_redirects_without_data_or_change(self):
        ticket = self.new_ticket()
        before = self.snapshot(ticket)
        client = Client(enforce_csrf_checks=True)
        client.get('/login/')
        token = client.cookies['csrftoken'].value
        for url in ['/', '/requests/new/', f'/requests/{ticket.pk}/']:
            response = client.get(url)
            self.assertRedirects(response, f'/login/?next={url}', fetch_redirect_response=False)
            self.assertNotContains(response, self.report['description'], status_code=302)
        for url, data in [(f'/requests/{ticket.pk}/start/', {'version': 1}), ('/requests/new/', self.report)]:
            response = client.post(url, {**data, 'csrfmiddlewaretoken': token})
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.url.startswith('/login/'))
        self.assertEqual(self.snapshot(ticket), before)
        self.assertEqual(Ticket.objects.count(), 1)

    def test_tc04_signed_out_session_cookie_cannot_be_reused(self):
        client = Client()
        client.post('/login/', {'username': 'studentA', 'password': PASSWORD})
        old_session = client.cookies['sessionid'].value
        self.assertRedirects(client.post('/logout/'), '/login/')
        replay = Client()
        replay.cookies['sessionid'] = old_session
        self.assertRedirects(replay.get('/'), '/login/?next=/')


class SubmitAndViewTests(SrsTestCase):
    def test_tc05_requester_submission_creates_initial_record(self):
        client = self.as_user(self.req_a)
        response = client.post('/requests/new/', self.report)
        ticket = Ticket.objects.get()
        self.assertRedirects(response, f'/requests/{ticket.pk}/')
        self.assertEqual((ticket.owner, ticket.status, ticket.priority, ticket.worker, ticket.version),
                         (self.req_a, 'submitted', 'Medium', None, 1))
        self.assertIsNotNone(ticket.created_at)
        self.assertEqual(ticket.history.count(), 1)
        self.assertContains(client.get(response.url), f'FT-{ticket.pk:04d}')

    # Gap: location is free text. SRS 3.6.1 needs a seeded building/room list (CDR open item, T08).
    @expectedFailure
    def test_tc05_location_is_picked_from_seeded_building_and_room_list(self):
        self.assertContains(self.as_user(self.req_a).get('/requests/new/'), '<select name="location"')

    def test_tc06_field_boundaries_after_trim(self):
        client = self.as_user(self.req_a)
        rejected = [('description', ' ' + 'd' * 9 + ' '), ('description', 'd' * 1001), ('description', '     '),
                    ('category', 'Unsupported')]
        for field, value in rejected:
            response = client.post('/requests/new/', {**self.report, field: value})
            self.assertContains(response, 'Please correct the highlighted fields')
            self.assertContains(response, self.report['location'])  # entered values are kept
        self.assertEqual(Ticket.objects.count(), 0)
        for description in [' ' + 'd' * 10 + ' ', 'd' * 1000]:
            self.assertEqual(client.post('/requests/new/', {**self.report, 'description': description}).status_code, 302)
        self.assertEqual(sorted(len(t.description) for t in Ticket.objects.all()), [10, 1000])
        for extra in ['owner', 'status', 'role', 'version']:
            self.assertEqual(client.post('/requests/new/', {**self.report, extra: '1'}).status_code, 400)
        self.assertEqual(Ticket.objects.count(), 2)

    def test_tc06_resolution_note_boundaries_after_trim(self):
        ticket = self.drive(self.new_ticket(), 'in_progress')
        for note in [' ' + 'n' * 9 + ' ', 'n' * 1001, '          ']:
            before = self.snapshot(ticket)
            self.assertEqual(self.act(self.worker_a, ticket, 'resolve', resolution_note=note).status_code, 400)
            self.assertEqual(self.snapshot(ticket), before)
        self.assertEqual(self.act(self.worker_a, ticket, 'resolve', resolution_note='n' * 1000).status_code, 302)
        other = self.drive(self.new_ticket(), 'in_progress', self.worker_b)
        self.assertEqual(self.act(self.worker_b, other, 'resolve', resolution_note=' ' + 'n' * 10 + ' ').status_code, 302)
        other.refresh_from_db()
        self.assertEqual(other.resolution_note, 'n' * 10)

    # Gap: location is free text, so a value outside the seeded list cannot be rejected yet (T08).
    @expectedFailure
    def test_tc06_location_not_in_list_is_rejected(self):
        response = self.as_user(self.req_a).post('/requests/new/', {**self.report, 'location': 'Not A Real Room 999'})
        self.assertContains(response, 'Please correct the highlighted fields')

    def test_tc07_dashboard_scope_and_order(self):
        own_old = self.new_ticket(location='Own older room')
        own_new = self.new_ticket(location='Own newer room')
        theirs = self.new_ticket(self.req_b, location='Other student room')
        assigned = self.drive(self.new_ticket(self.req_b, location='Assigned to A'), 'assigned')
        same_time = timezone.now() - timedelta(hours=1)
        Ticket.objects.filter(pk__in=[own_old.pk, own_new.pk]).update(updated_at=same_time)
        ids = lambda user: [t.pk for t in self.as_user(user).get('/').context['page']]  # noqa: E731
        self.assertEqual(ids(self.req_a), [own_new.pk, own_old.pk])  # same time: higher ID first
        self.assertEqual(ids(self.worker_a), [assigned.pk])
        self.assertEqual(ids(self.worker_b), [])
        self.assertEqual(ids(self.admin), [assigned.pk, theirs.pk, own_new.pk, own_old.pk])

    # Gap: dashboard rows don't show the last action and the actor's role (FR-07, PDR-1, T07).
    @expectedFailure
    def test_tc07_dashboard_row_shows_last_action_and_actor_role(self):
        self.drive(self.new_ticket(), 'assigned')
        response = self.as_user(self.req_a).get('/')
        rows = re.search(r'<div class="request-list">(.*?)<div class="pagination">', response.content.decode(), re.S)
        self.assertIn('Worker assigned', rows.group(1))
        self.assertIn('Administrator', rows.group(1))

    def test_tc08_detail_shows_report_people_state_note_and_full_history(self):
        unassigned = self.new_ticket()
        response = self.view(self.admin, unassigned)
        for text in [self.report['description'], self.report['location'], 'Student A', 'Unassigned', 'Medium',
                     'Submitted']:
            self.assertContains(response, text)
        resolved = self.drive(self.new_ticket(), 'resolved')
        for viewer in (self.req_a, self.admin, self.worker_a):
            response = self.view(viewer, resolved)
            for text in ['Worker A', 'Resolved', self.note]:
                self.assertContains(response, text)
            self.assertEqual(self.timeline(response).count('<li>'), resolved.history.count())

    def test_tc09_status_and_category_filters_alone_and_combined(self):
        self.drive(self.new_ticket(location='Electrical assigned'), 'assigned')
        self.new_ticket(location='Electrical submitted')
        self.new_ticket(location='Plumbing submitted', category='Plumbing')
        self.new_ticket(self.req_b, location='Someone else plumbing', category='Plumbing')
        client = self.as_user(self.req_a)
        locations = lambda query: sorted(t.location for t in client.get('/' + query).context['page'])  # noqa: E731
        self.assertEqual(locations('?status=submitted'), ['Electrical submitted', 'Plumbing submitted'])
        self.assertEqual(locations('?category=Plumbing'), ['Plumbing submitted'])
        self.assertEqual(locations('?status=submitted&category=Electrical'), ['Electrical submitted'])
        self.assertContains(client.get('/?status=resolved&category=HVAC'), 'No matching requests')

    # Gap: the dashboard has no location filter; FR-09 lists status, category and location (T08).
    @expectedFailure
    def test_tc09_location_filter(self):
        self.new_ticket(location='Library Room 204')
        self.new_ticket(location='Science Hall Room 110')
        page = self.as_user(self.req_a).get('/?location=Library Room 204').context['page']
        self.assertEqual([t.location for t in page], ['Library Room 204'])

    def test_tc21_filters_apply_before_paging_and_links_keep_them(self):
        for index in range(21):
            self.new_ticket(location=f'Match {index}')
        self.new_ticket(location='Other category', category='HVAC')
        for index in range(5):
            self.new_ticket(self.req_b, location=f'Not mine {index}')
        client = self.as_user(self.req_a)
        query = '?status=submitted&category=Electrical&priority=Medium'
        first = client.get('/' + query)
        self.assertEqual((first.context['page'].number, len(first.context['page'])), (1, 20))
        self.assertEqual(first.context['page'].paginator.count, 21)
        self.assertContains(first, 'href="?status=submitted&amp;category=Electrical&amp;priority=Medium&page=2"')
        second = client.get('/' + query + '&page=2')
        self.assertEqual([t.location for t in second.context['page']], ['Match 0'])
        changed = client.get('/?status=submitted&category=HVAC&priority=')
        self.assertEqual((changed.context['page'].number, changed.context['page'].paginator.count), (1, 1))


class WorkflowTests(SrsTestCase):
    def test_tc10_admin_assigns_only_an_active_worker(self):
        ticket = self.new_ticket()
        for bad in (self.inactive, self.req_b, self.admin):
            before = self.snapshot(ticket)
            self.assertEqual(self.act(self.admin, ticket, 'assign', worker=bad.pk).status_code, 400)
            self.assertEqual(self.snapshot(ticket), before)
        self.assertEqual(self.act(self.admin, ticket, 'assign', worker=self.worker_a.pk).status_code, 302)
        ticket.refresh_from_db()
        self.assertEqual((ticket.status, ticket.worker), ('assigned', self.worker_a))

    def test_tc11_admin_sets_each_priority_without_changing_status_or_worker(self):
        for state, worker in [('submitted', None), ('assigned', self.worker_a), ('in_progress', self.worker_b)]:
            ticket = self.drive(self.new_ticket(), state, worker)
            for priority in ('High', 'Low', 'Medium'):
                self.assertEqual(self.act(self.admin, ticket, 'priority', priority=priority).status_code, 302)
                ticket.refresh_from_db()
                self.assertEqual((ticket.priority, ticket.status, ticket.worker_id),
                                 (priority, state, worker.pk if worker else None))

    def test_tc12_assigned_worker_starts_work(self):
        ticket = self.drive(self.new_ticket(), 'assigned')
        self.assertEqual(self.act(self.worker_a, ticket, 'start').status_code, 302)
        ticket.refresh_from_db()
        self.assertEqual((ticket.status, ticket.worker), ('in_progress', self.worker_a))

    def test_tc13_assigned_worker_resolves_with_note(self):
        ticket = self.drive(self.new_ticket(), 'in_progress')
        started = timezone.now()
        self.assertEqual(self.act(self.worker_a, ticket, 'resolve', resolution_note=self.note).status_code, 302)
        ticket.refresh_from_db()
        self.assertEqual((ticket.status, ticket.resolution_note), ('resolved', self.note))
        self.assertGreaterEqual(ticket.resolved_at, started)

    def test_tc19_reassignment_moves_access_immediately(self):
        for state in ('assigned', 'in_progress'):
            ticket = self.drive(self.new_ticket(), state, self.worker_a)
            history = ticket.history.count()
            self.assertEqual(self.act(self.admin, ticket, 'assign', worker=self.worker_b.pk).status_code, 302)
            ticket.refresh_from_db()
            self.assertEqual((ticket.status, ticket.worker), (state, self.worker_b))
            self.assertEqual(ticket.history.count(), history + 1)
            before = self.snapshot(ticket)
            self.assertContains(self.view(self.worker_a, ticket), DENIED, status_code=403)
            follow_up = 'start' if state == 'assigned' else 'resolve'
            self.assertEqual(self.act(self.worker_a, ticket, follow_up, resolution_note=self.note).status_code, 403)
            self.assertEqual(self.snapshot(ticket), before)
            self.assertEqual(self.view(self.worker_b, ticket).status_code, 200)
            self.drive_to_closed(ticket, self.worker_b)

    def drive_to_closed(self, ticket, worker):
        """Free the worker for the next loop (one open job per worker)."""
        ticket.refresh_from_db()
        if ticket.status == 'assigned':
            update_ticket(worker, ticket.pk, 'start', {'version': ticket.version})
            ticket.refresh_from_db()
        update_ticket(worker, ticket.pk, 'resolve', {'version': ticket.version, 'resolution_note': self.note})

    def test_tc22_resubmitting_current_value_is_a_no_op_and_stale_is_409(self):
        ticket = self.drive(self.new_ticket(), 'assigned')
        before = self.snapshot(ticket)
        self.assertEqual(self.act(self.admin, ticket, 'assign', worker=self.worker_a.pk).status_code, 302)
        self.assertEqual(self.act(self.admin, ticket, 'priority', priority='Medium').status_code, 302)
        self.assertEqual(self.snapshot(ticket), before)
        for action, data in [('assign', {'worker': self.worker_a.pk}), ('priority', {'priority': 'Medium'})]:
            response = self.act(self.admin, ticket, action, version=ticket.version - 1, **data)
            self.assertContains(response, STALE, status_code=409)
        self.assertEqual(self.snapshot(ticket), before)


class AccessAndIntegrityTests(SrsTestCase):
    def test_tc14_out_of_role_or_record_is_403_without_content_and_unknown_id_is_404(self):
        ticket = self.drive(self.new_ticket(), 'assigned')
        before = self.snapshot(ticket)
        for user in (self.req_b, self.worker_b):
            response = self.view(user, ticket)
            self.assertContains(response, DENIED, status_code=403)
            self.assertNotContains(response, self.report['description'], status_code=403)
        attempts = [(self.req_a, 'assign', {'worker': self.worker_b.pk}), (self.req_a, 'priority', {'priority': 'High'}),
                    (self.req_a, 'start', {}), (self.req_b, 'cancel', {}), (self.worker_a, 'priority', {'priority': 'High'}),
                    (self.worker_a, 'cancel', {}), (self.worker_b, 'start', {}), (self.admin, 'start', {}),
                    (self.admin, 'resolve', {'resolution_note': self.note}), (self.admin, 'delete', {})]
        for user, action, data in attempts:
            response = self.act(user, ticket, action, **data)
            self.assertEqual(response.status_code, 403, (user.username, action))
            self.assertNotContains(response, self.report['description'], status_code=403)
        self.assertEqual(self.snapshot(ticket), before)
        # 403 is checked before 409: wrong state and stale version still give 403 to an outsider.
        self.assertEqual(self.act(self.worker_b, ticket, 'resolve', version=99, resolution_note=self.note).status_code, 403)
        self.assertEqual(self.as_user(self.admin).get('/requests/99999/').status_code, 404)
        missing = self.as_user(self.admin).post('/requests/99999/priority/', {'version': 1, 'priority': 'High'})
        self.assertEqual(missing.status_code, 404)

    def test_tc15_every_permitted_action_in_every_wrong_state_is_409(self):
        assigned = self.drive(self.new_ticket(), 'assigned', self.worker_a)
        progress = self.drive(self.new_ticket(), 'in_progress', self.worker_b)
        resolved = self.drive(self.new_ticket(), 'resolved', self.worker_c)
        cancelled = self.drive(self.new_ticket(), 'cancelled', self.worker_c)
        cases = [(self.worker_b, progress, 'start', {}), (self.worker_c, resolved, 'start', {}),
                 (self.worker_c, cancelled, 'start', {}),
                 (self.worker_a, assigned, 'resolve', {'resolution_note': self.note}),
                 (self.worker_c, resolved, 'resolve', {'resolution_note': self.note}),
                 (self.worker_c, cancelled, 'resolve', {'resolution_note': self.note}),
                 (self.admin, resolved, 'assign', {'worker': self.worker_a.pk}),
                 (self.admin, cancelled, 'assign', {'worker': self.worker_a.pk}),
                 (self.admin, resolved, 'priority', {'priority': 'High'}),
                 (self.admin, cancelled, 'priority', {'priority': 'High'}),
                 (self.req_a, progress, 'cancel', {}), (self.req_a, resolved, 'cancel', {}),
                 (self.req_a, cancelled, 'cancel', {})]
        for user, ticket, action, data in cases:
            before = self.snapshot(ticket)
            response = self.act(user, ticket, action, **data)
            self.assertContains(response, NOT_ALLOWED, status_code=409, msg_prefix=f'{action} on {ticket.status}')
            self.assertEqual(self.snapshot(ticket), before)

    def test_tc16_each_change_adds_exactly_one_history_entry(self):
        self.as_user(self.req_a).post('/requests/new/', self.report)
        ticket = Ticket.objects.get()
        steps = [(self.admin, 'assign', {'worker': self.worker_a.pk}), (self.admin, 'assign', {'worker': self.worker_b.pk}),
                 (self.admin, 'priority', {'priority': 'High'}), (self.worker_b, 'start', {}),
                 (self.worker_b, 'resolve', {'resolution_note': self.note})]
        for user, action, data in steps:
            self.assertEqual(self.act(user, ticket, action, **data).status_code, 302)
        entries = list(ticket.history.all())
        self.assertEqual([(e.action, e.actor) for e in entries], [
            ('Submitted', self.req_a), ('Worker assigned', self.admin), ('Worker assigned', self.admin),
            ('Priority changed', self.admin), ('Work started', self.worker_b), ('Resolved', self.worker_b)])
        self.assertEqual(entries[2].changes, {'worker_id': {'old': self.worker_a.pk, 'new': self.worker_b.pk}})
        self.assertEqual(entries[3].changes, {'priority': {'old': 'Medium', 'new': 'High'}})
        for entry in entries:
            self.assertEqual(entry.created_at.utcoffset(), timedelta(0))
        for route in ('history', 'edit', 'delete', 'reopen'):
            self.assertEqual(self.act(self.admin, ticket, route).status_code, 403)
        self.assertEqual(ticket.history.count(), 6)

    # Gap: history stores the actor but no actor-role snapshot (FR-16; CDR playbook, T07).
    @expectedFailure
    def test_tc16_history_entry_records_actor_role(self):
        self.assertIn('actor_role', [field.name for field in History._meta.get_fields()])

    def test_tc17_second_form_on_same_version_is_rejected(self):
        ticket = self.drive(self.new_ticket(), 'assigned')
        version = ticket.version
        self.assertEqual(self.act(self.admin, ticket, 'priority', version=version, priority='High').status_code, 302)
        ticket.refresh_from_db()
        self.assertEqual(ticket.version, version + 1)
        before = self.snapshot(ticket)
        self.assertContains(self.act(self.admin, ticket, 'priority', version=version, priority='Low'), STALE,
                            status_code=409)
        self.assertEqual(self.snapshot(ticket), before)

    def test_tc18_failed_request_or_history_write_saves_nothing(self):
        client = self.as_user(self.req_a)
        for target in ('maintenance.services.Ticket.objects.create', 'maintenance.services.History.objects.create'):
            with patch(target, side_effect=DatabaseError('injected')):
                response = client.post('/requests/new/', self.report)
            self.assertContains(response, 'Unable to save. Please try again', status_code=503)
            self.assertNotContains(response, 'injected', status_code=503)
            self.assertEqual((Ticket.objects.count(), History.objects.count()), (0, 0))
        ticket = self.new_ticket()
        for target in ('django.db.models.query.QuerySet.update', 'maintenance.services.History.objects.create'):
            before = self.snapshot(ticket)
            with patch(target, side_effect=DatabaseError('injected')):
                response = self.act(self.admin, ticket, 'priority', priority='High')
            self.assertContains(response, 'Unable to save. Please try again', status_code=503)
            self.assertEqual(self.snapshot(ticket), before)

    def test_tc20_resolved_request_cannot_change(self):
        ticket = self.drive(self.new_ticket(), 'resolved')
        before = self.snapshot(ticket)
        workflow = [(self.admin, 'assign', {'worker': self.worker_b.pk}), (self.admin, 'priority', {'priority': 'High'}),
                    (self.worker_a, 'start', {}), (self.worker_a, 'resolve', {'resolution_note': self.note}),
                    (self.req_a, 'cancel', {})]
        for user, action, data in workflow:
            self.assertContains(self.act(user, ticket, action, **data), NOT_ALLOWED, status_code=409)
        others = [(self.req_a, 'assign', {'worker': self.worker_b.pk}), (self.req_b, 'cancel', {}),
                  (self.worker_b, 'resolve', {'resolution_note': self.note}), (self.worker_a, 'priority', {'priority': 'Low'})]
        for user, action, data in others:
            self.assertEqual(self.act(user, ticket, action, **data).status_code, 403)
        for route in ('edit', 'delete', 'reopen'):
            for user in (self.req_a, self.admin, self.worker_a):
                self.assertEqual(self.act(user, ticket, route).status_code, 403)
        self.assertEqual(self.snapshot(ticket), before)


class CrossRoleTests(SrsTestCase):
    def test_tc23_new_report_reaches_admin_now_and_worker_only_after_assignment(self):
        self.as_user(self.req_a).post('/requests/new/', self.report)
        ticket = Ticket.objects.get()
        self.assertContains(self.as_user(self.admin).get('/'), self.report['location'])
        self.assertContains(self.view(self.admin, ticket), self.report['description'])
        for worker in (self.worker_a, self.worker_b):
            self.assertNotContains(self.as_user(worker).get('/'), self.report['location'])
            self.assertEqual(self.view(worker, ticket).status_code, 403)
        update_ticket(self.admin, ticket.pk, 'assign', {'worker': self.worker_a, 'version': ticket.version})
        self.assertContains(self.as_user(self.worker_a).get('/'), self.report['location'])
        self.assertContains(self.view(self.worker_a, ticket), self.report['description'])
        self.assertEqual(self.view(self.worker_b, ticket).status_code, 403)

    def test_tc24_each_admin_or_worker_action_is_visible_to_every_authorized_viewer(self):
        """IT-13 core: 5 event types x 3 viewer roles = 15 fresh reads, plus outsiders denied."""
        ticket = self.new_ticket()
        events = [(self.admin, 'assign', {'worker': self.worker_a.pk}, self.worker_a, ['Assigned', 'Worker A']),
                  (self.admin, 'assign', {'worker': self.worker_b.pk}, self.worker_b, ['Assigned', 'Worker B']),
                  (self.admin, 'priority', {'priority': 'High'}, self.worker_b, ['High']),
                  (self.worker_b, 'start', {}, self.worker_b, ['In Progress']),
                  (self.worker_b, 'resolve', {'resolution_note': self.note}, self.worker_b, ['Resolved', self.note])]
        reads = 0
        for user, action, data, current, expected in events:
            self.assertEqual(self.act(user, ticket, action, **data).status_code, 302)
            history = ticket.history.count()
            timelines = []
            for viewer in (self.req_a, self.admin, current):
                response = self.view(viewer, ticket)
                for text in expected:
                    self.assertContains(response, text)
                self.assertEqual(self.timeline(response).count('<li>'), history)
                self.assertIn('no-store', response['Cache-Control'])
                timelines.append(self.timeline(response))
                reads += 1
            self.assertEqual(len(set(timelines)), 1)  # everyone reads the same history
            outsiders = [self.req_b, self.worker_c] + ([self.worker_a] if current != self.worker_a else [])
            for outsider in outsiders:
                self.assertEqual(self.view(outsider, ticket).status_code, 403)
        self.assertEqual(reads, 15)

    def test_tc25_history_is_identical_for_every_viewer(self):
        ticket = self.drive(self.new_ticket(), 'resolved')
        timelines = [self.timeline(self.view(viewer, ticket)) for viewer in (self.req_a, self.admin, self.worker_a)]
        self.assertEqual(len(set(timelines)), 1)
        entries = timelines[0].split('<li>')[1:]
        self.assertEqual(len(entries), ticket.history.count())
        for entry, event in zip(entries, ticket.history.all()):
            self.assertIn(event.action, entry)
            self.assertIn(event.actor.first_name, entry)
            self.assertIn('UTC', entry)
            self.assertIn('→', entry)  # old → new values

    # Gap: history shows the actor's name but not their role, and shows worker_id instead of the
    # worker's name (FR-25; CDR known gap, T07).
    @expectedFailure
    def test_tc25_history_shows_actor_role_and_worker_name(self):
        ticket = self.drive(self.new_ticket(), 'assigned')
        history = self.timeline(self.view(self.req_a, ticket))
        self.assertIn('Requester', history)
        self.assertIn('Administrator', history)
        self.assertIn('Worker A', history)


class CacheTests(SrsTestCase):
    def test_nfr13_pages_for_signed_in_users_are_not_stored(self):
        ticket = self.drive(self.new_ticket(), 'assigned')
        pages = [(self.req_a, '/'), (self.req_a, f'/requests/{ticket.pk}/'), (self.req_a, '/requests/new/'),
                 (self.worker_a, f'/requests/{ticket.pk}/'), (self.admin, '/'),
                 (self.worker_b, f'/requests/{ticket.pk}/'),  # the 403 page too
                 (self.admin, '/requests/99999/')]  # and the 404 page
        for user, url in pages:
            response = self.as_user(user).get(url)
            self.assertIn('no-store', response.get('Cache-Control', ''), url)
        error = self.act(self.admin, ticket, 'assign', version=99, worker=self.worker_b.pk)
        self.assertIn('no-store', error['Cache-Control'])

    def test_nfr13_replaced_worker_and_signed_out_user_get_no_cached_copy(self):
        ticket = self.drive(self.new_ticket(), 'assigned', self.worker_a)
        client = self.as_user(self.worker_a)
        self.assertIn('no-store', client.get(f'/requests/{ticket.pk}/')['Cache-Control'])
        update_ticket(self.admin, ticket.pk, 'assign', {'worker': self.worker_b, 'version': ticket.version})
        response = client.get(f'/requests/{ticket.pk}/')
        self.assertEqual(response.status_code, 403)
        self.assertNotContains(response, self.report['description'], status_code=403)
        client.post('/logout/')
        self.assertEqual(client.get('/').status_code, 302)
