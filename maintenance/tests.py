from datetime import timedelta
from io import StringIO
from pathlib import Path
import tempfile
from unittest.mock import patch
from django.core.management import call_command, CommandError
from django.test import TestCase, Client
from django.urls import reverse
from django.db import DatabaseError
from django.utils import timezone
from .models import User, Ticket, History, LoginAttempt
from .services import create_ticket, update_ticket, Conflict

class WorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student=User.objects.create_user(username='student',password='test-only-password',role='requester')
        cls.other=User.objects.create_user(username='other',password='test-only-password',role='requester')
        cls.admin=User.objects.create_user(username='admin',password='test-only-password',role='administrator')
        cls.worker=User.objects.create_user(username='worker',password='test-only-password',role='worker')
        cls.worker2=User.objects.create_user(username='worker2',password='test-only-password',role='worker')
    def setUp(self):
        self.data={'location':'Library Room 204','category':'Electrical','description':'The projector will not turn on.'}
        self.ticket=create_ticket(self.student,self.data)
    def signin(self,user):
        self.client.force_login(user)
    def post_action(self,user,action,**data):
        self.signin(user)
        self.ticket.refresh_from_db()
        return self.client.post(reverse('action',args=[self.ticket.pk,action]),{'version':self.ticket.version,**data})
    def assign(self):
        self.assertEqual(self.post_action(self.admin,'assign',worker=self.worker.pk).status_code,302)
    def test_complete_workflow(self):
        self.assign()
        self.assertEqual(self.post_action(self.worker,'start').status_code,302)
        self.assertEqual(self.post_action(self.worker,'resolve',resolution_note='Replaced cable and verified the projector works.').status_code,302)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status,'resolved')
        self.assertEqual(self.ticket.history.count(),4)
        self.assertIsNotNone(self.ticket.resolved_at)
        self.assertEqual(self.ticket.version,4)
    def test_login_invalid_and_inactive(self):
        self.assertContains(self.client.post('/login/',{'username':'student','password':'wrong'}),'Invalid username or password')
        self.student.is_active=False; self.student.save()
        self.assertContains(self.client.post('/login/',{'username':'student','password':'test-only-password'}),'Invalid username or password')
    def test_login_and_logout(self):
        self.assertEqual(self.client.post('/login/',{'username':'student','password':'test-only-password'}).status_code,302)
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertEqual(self.client.get('/logout/').status_code,405)
        self.assertEqual(self.client.post('/logout/').status_code,302)
        self.assertEqual(self.client.get('/').status_code,302)
    def test_anonymous_protected(self):
        for url in ['/', '/requests/new/', f'/requests/{self.ticket.pk}/']:
            self.assertEqual(self.client.get(url).status_code,302)
        self.assertEqual(self.client.post(f'/requests/{self.ticket.pk}/start/',{'version':1}).status_code,302)
    def test_owner_scope_and_admin_scope(self):
        second=create_ticket(self.other,dict(self.data,location='Other private location'))
        self.signin(self.student)
        self.assertNotContains(self.client.get('/'),'Other private location')
        self.assertEqual(self.client.get(f'/requests/{second.pk}/').status_code,403)
        self.signin(self.admin)
        self.assertContains(self.client.get('/'),'Other private location')
    def test_assignment_restricts_workers(self):
        self.assign()
        self.signin(self.worker2)
        self.assertEqual(self.client.get(f'/requests/{self.ticket.pk}/').status_code,403)
        self.assertEqual(self.post_action(self.worker2,'start').status_code,403)
        self.assertEqual(self.post_action(self.admin,'assign',worker=self.worker2.pk).status_code,302)
        self.signin(self.worker)
        self.assertEqual(self.client.get(f'/requests/{self.ticket.pk}/').status_code,403)
        self.assertEqual(self.post_action(self.worker,'start').status_code,403)
    def test_wrong_role_and_unknown_action(self):
        self.assertEqual(self.post_action(self.student,'assign',worker=self.worker.pk).status_code,403)
        self.assertEqual(self.post_action(self.worker,'priority',priority='High').status_code,403)
        self.assertEqual(self.post_action(self.admin,'delete').status_code,403)
        for user in [self.admin,self.worker]:
            self.signin(user)
            self.assertEqual(self.client.post('/requests/new/',self.data).status_code,403)
    def test_missing_record(self):
        self.signin(self.admin)
        self.assertEqual(self.client.get('/requests/99999/').status_code,404)
    def test_invalid_transition_and_short_resolution(self):
        self.assign()
        self.assertEqual(self.post_action(self.worker,'resolve',resolution_note='Valid length but incorrect state.').status_code,409)
        self.post_action(self.worker,'start')
        self.assertEqual(self.post_action(self.worker,'start').status_code,409)
        self.assertEqual(self.post_action(self.worker,'resolve',resolution_note='short').status_code,400)
    def test_resolved_read_only(self):
        self.assign(); self.post_action(self.worker,'start')
        self.post_action(self.worker,'resolve',resolution_note='Completed repair and checked operation.')
        for user,action,data in [(self.worker,'resolve',{'resolution_note':'Attempted repeat resolution.'}),
                                 (self.admin,'priority',{'priority':'High'}),(self.admin,'assign',{'worker':self.worker2.pk})]:
            self.assertEqual(self.post_action(user,action,**data).status_code,409)
        self.assertEqual(self.ticket.history.count(),4)
    def test_stale_forms_no_lost_update(self):
        self.assign(); self.ticket.refresh_from_db(); old=self.ticket.version
        self.post_action(self.admin,'priority',priority='High')
        self.assertEqual(self.client.post(reverse('action',args=[self.ticket.pk,'priority']),{'version':old,'priority':'Low'}).status_code,409)
        self.ticket.refresh_from_db(); self.assertEqual(self.ticket.priority,'High')
    def test_priority_noop(self):
        self.post_action(self.admin,'priority',priority='Medium')
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.version,1)
        self.assertEqual(self.ticket.history.count(),1)
    def test_invalid_worker(self):
        self.assertEqual(self.post_action(self.admin,'assign',worker=self.student.pk).status_code,400)
        self.worker.is_active=False; self.worker.save()
        self.assertEqual(self.post_action(self.admin,'assign',worker=self.worker.pk).status_code,400)
    def test_field_validation_and_trim(self):
        self.signin(self.student)
        for field,value in [('location','ab'),('location','a'*101),('description','a'*9),('description','a'*1001),('category','Unsupported')]:
            response=self.client.post('/requests/new/',dict(self.data,**{field:value}))
            self.assertContains(response,'Please correct the highlighted fields',status_code=400)
        self.assertEqual(Ticket.objects.count(),1)
        for location,description in [('Library Room 204','d'*10),('Science Hall Room 110','d'*1000)]:
            self.assertEqual(self.client.post('/requests/new/',dict(self.data,location=location,description=description)).status_code,302)
        before = Ticket.objects.count()
        self.assertEqual(self.client.post('/requests/new/',dict(self.data,location='  Library Room 204  ')).status_code,302)
        self.assertEqual(Ticket.objects.count(), before + 1)
        self.assertEqual(Ticket.objects.latest('pk').location, 'Library Room 204')
    def test_server_fields_rejected(self):
        self.signin(self.student)
        self.assertEqual(self.client.post('/requests/new/',dict(self.data,owner=self.other.pk)).status_code,400)
        self.assertEqual(self.post_action(self.admin,'priority',priority='High',status='resolved').status_code,400)
    def test_filters_pagination_and_empty(self):
        self.signin(self.student)
        for index in range(21): create_ticket(self.student,dict(self.data,location=f'Room {index}'))
        response=self.client.get('/?category=Electrical&status=submitted&priority=Medium')
        self.assertEqual(len(response.context['page']),20)
        self.assertTrue(response.context['page'].has_next())
        self.assertEqual(len(self.client.get('/?page=2').context['page']),2)
        self.assertContains(self.client.get('/?status=resolved'),'No matching requests')
    def test_html_escaped(self):
        self.ticket.description='<script>alert("xss")</script>'; self.ticket.save()
        self.signin(self.student)
        response=self.client.get(f'/requests/{self.ticket.pk}/')
        self.assertContains(response,'&lt;script&gt;')
        self.assertNotContains(response,'<script>')
    def test_csrf(self):
        client=Client(enforce_csrf_checks=True); client.force_login(self.student)
        self.assertEqual(client.post('/requests/new/',self.data).status_code,403)
        self.assertEqual(client.post('/logout/').status_code,403)
    def test_login_throttle_by_username_and_ip(self):
        for i in range(5): self.client.post('/login/',{'username':'student','password':'wrong'},REMOTE_ADDR=f'192.0.2.{i+1}')
        self.assertEqual(self.client.post('/login/',{'username':'student','password':'test-only-password'},REMOTE_ADDR='192.0.2.20').status_code,429)
        LoginAttempt.objects.all().delete()
        for i in range(5): self.client.post('/login/',{'username':f'unknown{i}','password':'wrong'})
        self.assertEqual(self.client.post('/login/',{'username':'student','password':'test-only-password'}).status_code,429)
        LoginAttempt.objects.update(created_at=timezone.now()-timedelta(minutes=11))
        self.assertEqual(self.client.post('/login/',{'username':'student','password':'test-only-password'}).status_code,302)
    def test_idle_timeout(self):
        self.signin(self.student); session=self.client.session
        session['last_activity']=(timezone.now()-timedelta(minutes=31)).timestamp(); session.save()
        self.assertEqual(self.client.get('/').status_code,302)
    def test_history_failure_rolls_back_create(self):
        with patch('maintenance.services.History.objects.create',side_effect=DatabaseError('injected')):
            with self.assertRaises(DatabaseError): create_ticket(self.student,self.data)
        self.assertEqual(Ticket.objects.count(),1)
    def test_history_failure_rolls_back_update(self):
        with patch('maintenance.services.History.objects.create',side_effect=DatabaseError('injected')):
            response=self.post_action(self.admin,'priority',priority='High')
        self.assertEqual(response.status_code,503)
        self.ticket.refresh_from_db(); self.assertEqual(self.ticket.priority,'Medium'); self.assertEqual(self.ticket.version,1)
    def test_review_and_forms_render(self):
        self.assertContains(self.client.get('/review/'),'FINAL REVIEW')
        self.signin(self.student)
        self.assertContains(self.client.get('/requests/new/'),'Report a campus issue')
        self.assertContains(self.client.get(f'/requests/{self.ticket.pk}/'),'Request history')


class BusyWorkerAndCancelTests(TestCase):
    """Demo rules: one open job per worker; the owner may cancel before work starts."""
    @classmethod
    def setUpTestData(cls):
        cls.student=User.objects.create_user(username='studentA',password='test-only-password',role='requester')
        cls.other=User.objects.create_user(username='studentB',password='test-only-password',role='requester')
        cls.admin=User.objects.create_user(username='admin',password='test-only-password',role='administrator')
        cls.worker=User.objects.create_user(username='workerA',password='test-only-password',role='worker')
        cls.worker2=User.objects.create_user(username='workerB',password='test-only-password',role='worker')
    def setUp(self):
        self.data={'location':'Library Room 204','category':'Electrical','description':'The projector will not turn on.'}
        self.first=create_ticket(self.student,self.data)
        self.second=create_ticket(self.other,dict(self.data,location='Science Hall Room 110'))
    def post(self,user,ticket,action,**data):
        self.client.force_login(user)
        ticket.refresh_from_db()
        return self.client.post(reverse('action',args=[ticket.pk,action]),{'version':ticket.version,**data})
    def assertUnchanged(self,ticket,status,worker,version,history):
        ticket.refresh_from_db()
        self.assertEqual((ticket.status,ticket.worker,ticket.version,ticket.history.count()),(status,worker,version,history))
    def test_busy_worker_cannot_take_second_request(self):
        self.assertEqual(self.post(self.admin,self.first,'assign',worker=self.worker.pk).status_code,302)
        for step in ('assigned','in_progress'):
            response=self.post(self.admin,self.second,'assign',worker=self.worker.pk)
            self.assertContains(response,f'is already working on FT-{self.first.pk:04d}',status_code=409)
            self.assertUnchanged(self.second,'submitted',None,1,1)
            if step=='assigned':
                self.assertEqual(self.post(self.worker,self.first,'start').status_code,302)
        self.assertEqual(self.post(self.admin,self.second,'assign',worker=self.worker2.pk).status_code,302)
        self.assertUnchanged(self.second,'assigned',self.worker2,2,2)
    def test_busy_worker_labelled_and_reassign_to_same_worker_allowed(self):
        self.post(self.admin,self.first,'assign',worker=self.worker.pk)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(f'/requests/{self.second.pk}/'),f'workerA (busy on FT-{self.first.pk:04d})')
        self.assertNotContains(self.client.get(f'/requests/{self.first.pk}/'),'busy on')
        # Re-submitting the current worker is a no-op, not a busy conflict with itself.
        self.assertEqual(self.post(self.admin,self.first,'assign',worker=self.worker.pk).status_code,302)
        self.assertUnchanged(self.first,'assigned',self.worker,2,2)
    def test_worker_free_again_after_resolve_or_cancel(self):
        self.post(self.admin,self.first,'assign',worker=self.worker.pk)
        self.post(self.worker,self.first,'start')
        self.post(self.worker,self.first,'resolve',resolution_note='Replaced the projector cable and tested it.')
        self.assertEqual(self.post(self.admin,self.second,'assign',worker=self.worker.pk).status_code,302)
        self.assertEqual(self.post(self.other,self.second,'cancel').status_code,302)
        third=create_ticket(self.student,dict(self.data,location='Arts Building Room 305'))
        self.assertEqual(self.post(self.admin,third,'assign',worker=self.worker.pk).status_code,302)
    def test_owner_cancels_before_work_starts(self):
        self.assertEqual(self.post(self.student,self.first,'cancel').status_code,302)
        self.assertUnchanged(self.first,'cancelled',None,2,2)
        self.post(self.admin,self.second,'assign',worker=self.worker2.pk)
        self.assertEqual(self.post(self.other,self.second,'cancel').status_code,302)
        self.assertUnchanged(self.second,'cancelled',self.worker2,3,3)
        event=self.second.history.last()
        self.assertEqual((event.action,event.actor,event.changes['status']),
                         ('Cancelled by requester',self.other,{'old':'assigned','new':'cancelled'}))
    def test_only_owner_can_cancel(self):
        self.post(self.admin,self.first,'assign',worker=self.worker.pk)
        for user in (self.other,self.worker,self.worker2,self.admin):
            self.assertEqual(self.post(user,self.first,'cancel').status_code,403)
        self.assertUnchanged(self.first,'assigned',self.worker,2,2)
    def test_cancel_blocked_once_work_started_or_closed(self):
        self.post(self.admin,self.first,'assign',worker=self.worker.pk)
        self.post(self.worker,self.first,'start')
        self.assertEqual(self.post(self.student,self.first,'cancel').status_code,409)
        self.assertUnchanged(self.first,'in_progress',self.worker,3,3)
        self.post(self.worker,self.first,'resolve',resolution_note='Replaced the projector cable and tested it.')
        self.assertEqual(self.post(self.student,self.first,'cancel').status_code,409)
        self.assertUnchanged(self.first,'resolved',self.worker,4,4)
    def test_cancelled_is_read_only_and_still_visible(self):
        self.post(self.admin,self.second,'assign',worker=self.worker2.pk)
        self.post(self.other,self.second,'cancel')
        for user,action,data in [(self.admin,'assign',{'worker':self.worker.pk}),(self.admin,'priority',{'priority':'High'}),
                                 (self.worker2,'start',{}),(self.other,'cancel',{})]:
            self.assertEqual(self.post(user,self.second,action,**data).status_code,409)
        self.assertUnchanged(self.second,'cancelled',self.worker2,3,3)
        for user in (self.other,self.worker2,self.admin):
            self.client.force_login(user)
            response=self.client.get(f'/requests/{self.second.pk}/')
            self.assertContains(response,'Request cancelled')
            self.assertNotContains(response,'Cancel this request')
        for user in (self.student,self.worker):
            self.client.force_login(user)
            self.assertEqual(self.client.get(f'/requests/{self.second.pk}/').status_code,403)
    def test_cancel_button_only_for_owner_before_work_starts(self):
        url=f'/requests/{self.first.pk}/'
        self.client.force_login(self.student)
        self.assertContains(self.client.get(url),'Cancel this request')
        self.post(self.admin,self.first,'assign',worker=self.worker.pk)
        for user in (self.admin,self.worker):
            self.client.force_login(user)
            self.assertNotContains(self.client.get(url),'Cancel this request')
        self.post(self.worker,self.first,'start')
        self.client.force_login(self.student)
        self.assertNotContains(self.client.get(url),'Cancel this request')


class DemoScriptTests(TestCase):
    """Runs the class demo script in docs/DEMO.md end to end, starting from the real seed command."""
    password='test-only-demo-password'
    def setUp(self):
        # CI has no .env, so point the seed command at a temporary one.
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        env=Path(tmp.name)/'.env'; env.write_text(f'# demo\nFIXTRACK_DEMO_PASSWORD={self.password}\n')
        with patch('maintenance.management.commands.seed_demo.ENV_FILE',env):
            call_command('seed_demo',stdout=StringIO())
        self.c={}
        for name in ('studentA','studentB','admin','workerA','workerB'):
            self.c[name]=Client()
            self.assertEqual(self.c[name].post('/login/',{'username':name,'password':self.password}).status_code,302)
        self.user={u.username:u for u in User.objects.all()}
    def act(self,who,ticket,action,**data):
        ticket.refresh_from_db()
        return self.c[who].post(f'/requests/{ticket.pk}/{action}/',{'version':ticket.version,**data})
    def view(self,who,ticket):
        return self.c[who].get(f'/requests/{ticket.pk}/')
    def test_demo_script_end_to_end(self):
        # 1. studentA submits requestA.
        self.c['studentA'].post('/requests/new/',{'location':'Library Room 204','category':'Electrical',
                                                  'description':'The classroom projector will not turn on.'})
        req_a=Ticket.objects.get(location='Library Room 204')
        # 2. admin views it and assigns workerA.
        self.assertContains(self.view('admin',req_a),'The classroom projector will not turn on.')
        self.assertEqual(self.act('admin',req_a,'assign',worker=self.user['workerA'].pk).status_code,302)
        # 3. workerA starts work: In Progress.
        self.assertEqual(self.act('workerA',req_a,'start').status_code,302)
        req_a.refresh_from_db(); self.assertEqual(req_a.status,'in_progress')
        # 4. studentB submits requestB.
        self.c['studentB'].post('/requests/new/',{'location':'Science Hall Room 110','category':'Plumbing',
                                                  'description':'The sink faucet keeps dripping after it is closed.'})
        req_b=Ticket.objects.get(location='Science Hall Room 110')
        # 5. admin cannot assign requestB to workerA (busy), then assigns workerB.
        self.assertContains(self.view('admin',req_b),f'workerA (busy on FT-{req_a.pk:04d})')
        self.assertContains(self.act('admin',req_b,'assign',worker=self.user['workerA'].pk),
                            'Worker A is already working on',status_code=409)
        req_b.refresh_from_db(); self.assertEqual((req_b.status,req_b.worker_id,req_b.version),('submitted',None,1))
        self.assertEqual(self.act('admin',req_b,'assign',worker=self.user['workerB'].pk).status_code,302)
        # 6. Students and workers cannot see or change each other's requests.
        for who,ticket in [('studentA',req_b),('studentB',req_a),('workerA',req_b),('workerB',req_a)]:
            self.assertEqual(self.view(who,ticket).status_code,403)
            self.assertNotContains(self.c[who].get('/'),ticket.description)
            self.assertNotIn(ticket.pk, [t.pk for t in self.c[who].get('/').context['page']])
        self.assertEqual(self.act('workerA',req_b,'start').status_code,403)
        self.assertEqual(self.act('workerB',req_a,'resolve',resolution_note='Trying to close a job that is not mine.').status_code,403)
        self.assertEqual(self.act('studentA',req_b,'cancel').status_code,403)
        # 7. workerA marks requestA done; studentA, workerA and admin see it.
        note='Replaced the projector cable and verified the display works.'
        self.assertEqual(self.act('workerA',req_a,'resolve',resolution_note=note).status_code,302)
        for who in ('studentA','workerA','admin'):
            response=self.view(who,req_a)
            self.assertContains(response,'Resolved'); self.assertContains(response,note)
        # 8. studentB cancels requestB; studentB, workerB and admin see it.
        self.assertEqual(self.act('studentB',req_b,'cancel').status_code,302)
        for who in ('studentB','workerB','admin'):
            response=self.view(who,req_b)
            self.assertContains(response,'Request cancelled'); self.assertContains(response,'Cancelled by requester')
        for who in ('studentA','workerA'):
            self.assertEqual(self.view(who,req_b).status_code,403)
        req_a.refresh_from_db(); req_b.refresh_from_db()
        self.assertEqual((req_a.status,req_a.worker,req_a.history.count()),('resolved',self.user['workerA'],4))
        self.assertEqual((req_b.status,req_b.worker,req_b.history.count()),('cancelled',self.user['workerB'],3))


class SeedPasswordTests(TestCase):
    """The demo password comes only from the git-ignored .env file (SRS NFR-06)."""
    def seed_with(self,content):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        env=Path(tmp.name)/'.env'
        if content is not None:
            env.write_text(content)
        with patch('maintenance.management.commands.seed_demo.ENV_FILE',env):
            call_command('seed_demo',stdout=StringIO())
    def test_missing_or_empty_env_creates_no_accounts(self):
        for content in (None,'','OTHER_SETTING=1\n','FIXTRACK_DEMO_PASSWORD=\n'):
            with self.assertRaises(CommandError):
                self.seed_with(content)
            self.assertEqual(User.objects.count(),0)
    def test_password_read_from_env_with_quotes_and_comments(self):
        self.seed_with('# FixTrack local settings\nOTHER=1\nFIXTRACK_DEMO_PASSWORD="quoted-test-password"\n')
        self.assertEqual(sorted(User.objects.values_list('username',flat=True)),
                         ['admin','studentA','studentB','workerA','workerB'])
        for user in User.objects.all():
            self.assertTrue(user.check_password('quoted-test-password'))
            self.assertNotIn('quoted-test-password',user.password)


class DemoEndStateTests(TestCase):
    """demo_end_state must leave the database exactly as a live run of docs/DEMO.md does."""
    def seed(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        env=Path(tmp.name)/'.env'; env.write_text('FIXTRACK_DEMO_PASSWORD=test-only-demo-password\n')
        with patch('maintenance.management.commands.seed_demo.ENV_FILE',env):
            call_command('seed_demo',stdout=StringIO())
    def test_end_state_matches_the_demo_script(self):
        self.seed()
        call_command('demo_end_state',stdout=StringIO())
        u={x.username:x for x in User.objects.all()}
        req_a=Ticket.objects.get(location='Library Room 204'); req_b=Ticket.objects.get(location='Science Hall Room 110')
        self.assertEqual((req_a.owner,req_a.worker,req_a.status,req_a.version),(u['studentA'],u['workerA'],'resolved',4))
        self.assertEqual(req_a.resolution_note,'Replaced the projector cable and verified the display works.')
        self.assertEqual((req_b.owner,req_b.worker,req_b.status,req_b.version),(u['studentB'],u['workerB'],'cancelled',3))
        self.assertEqual([(h.action,h.actor.username) for h in req_a.history.all()],
                         [('Submitted','studentA'),('Worker assigned','admin'),('Work started','workerA'),('Resolved','workerA')])
        self.assertEqual([(h.action,h.actor.username) for h in req_b.history.all()],
                         [('Submitted','studentB'),('Worker assigned','admin'),('Cancelled by requester','studentB')])
        for name,ticket,allowed in [('studentA',req_a,True),('workerA',req_a,True),('admin',req_a,True),('studentB',req_a,False),
                                    ('workerB',req_a,False),('studentB',req_b,True),('workerB',req_b,True),('admin',req_b,True),
                                    ('studentA',req_b,False),('workerA',req_b,False)]:
            self.client.force_login(u[name])
            self.assertEqual(self.client.get(f'/requests/{ticket.pk}/').status_code,200 if allowed else 403,(name,ticket.location))
    def test_refuses_without_accounts_or_when_requests_exist(self):
        with self.assertRaisesMessage(CommandError,'Run "python manage.py seed_demo" first'):
            call_command('demo_end_state',stdout=StringIO())
        self.seed()
        call_command('demo_end_state',stdout=StringIO())
        with self.assertRaisesMessage(CommandError,'Requests already exist'):
            call_command('demo_end_state',stdout=StringIO())
        self.assertEqual(Ticket.objects.count(),2)
