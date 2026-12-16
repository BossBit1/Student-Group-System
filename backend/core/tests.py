from datetime import timedelta
import csv
import io
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient
from django.test import TestCase
from .models import Extension, Form, FormationResponse, Issue, Membership, MembershipHistory, PeerReview, StudentGroup, User

STAFF = ('morgan.lee@example.edu', 'Staff-pass-2026!')
STUDENT = ('alex.chen@example.edu', 'Student-pass-2026!')


class SystemTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed', verbosity=0)

    def client_for(self, creds):
        c = APIClient()
        r = c.post('/api/auth/login/', {'email': creds[0], 'password': creds[1]}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        c.credentials(HTTP_AUTHORIZATION='Token ' + r.data['token'])
        return c

    # ---- authentication ----
    def test_login_wrong_password_is_generic(self):
        r = APIClient().post('/api/auth/login/', {'email': STAFF[0], 'password': 'nope'}, format='json')
        self.assertEqual(r.status_code, 401)
        self.assertIn('not recognised', r.data['error'])

    def test_passwords_are_hashed(self):
        self.assertNotEqual(User.objects.get(username=STAFF[0]).password, STAFF[1])
        self.assertTrue(User.objects.get(username=STAFF[0]).password.startswith('pbkdf2_'))

    def test_signup_validation_and_success(self):
        c = APIClient()
        bad = c.post('/api/auth/signup/', {'first_name': 'A'}, format='json')
        self.assertEqual(bad.status_code, 400)
        ok = c.post('/api/auth/signup/', {'first_name': 'New', 'last_name': 'Student', 'email': 'new.student@example.edu',
                    'student_id': 'S99999', 'password': 'Longpass-2026!x', 'confirm': 'Longpass-2026!x', 'terms': True}, format='json')
        self.assertEqual(ok.status_code, 201, ok.data)
        dup = c.post('/api/auth/signup/', {'first_name': 'New', 'last_name': 'Student', 'email': 'new.student@example.edu',
                     'student_id': 'S99999', 'password': 'Longpass-2026!x', 'confirm': 'Longpass-2026!x', 'terms': True}, format='json')
        self.assertEqual(dup.status_code, 400)

    # ---- role-based access ----
    def test_roles_are_enforced(self):
        student, staff, anon = self.client_for(STUDENT), self.client_for(STAFF), APIClient()
        for url in ('/api/staff/overview/', '/api/staff/groups/', '/api/staff/groups/export/', '/api/staff/reviews/', '/api/staff/issues/',
                    '/api/staff/flags/', '/api/staff/deadlines/', '/api/staff/forms/', '/api/staff/formation/', '/api/staff/stats/'):
            self.assertEqual(student.get(url).status_code, 403, url)
            self.assertEqual(anon.get(url).status_code, 401, url)
            self.assertEqual(staff.get(url).status_code, 200, url)
        for url in ('/api/student/home/', '/api/student/forms/'):
            self.assertEqual(staff.get(url).status_code, 403, url)
            self.assertEqual(student.get(url).status_code, 200, url)

    # ---- staff: groups ----
    def test_group_roster_export_is_csv_and_staff_only(self):
        staff, student, anon = self.client_for(STAFF), self.client_for(STUDENT), APIClient()
        response = staff.get('/api/staff/groups/export/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/csv', response['Content-Type'])
        self.assertIn('attachment; filename="group-roster.csv"', response['Content-Disposition'])
        rows = list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(rows[0], ['group', 'semester', 'first_name', 'last_name', 'email', 'student_id', 'role'])
        self.assertIn(['Cedar', '2026/27 S1', 'Alex', 'Chen', 'alex.chen@example.edu', 'S10428', 'Coordinator · Research'], rows)
        self.assertEqual(student.get('/api/staff/groups/export/').status_code, 403)
        self.assertEqual(anon.get('/api/staff/groups/export/').status_code, 401)

    def test_group_create_change_and_history(self):
        staff = self.client_for(STAFF)
        cedar = StudentGroup.objects.get(name='Cedar')
        sam = User.objects.get(first_name='Sam')
        self.assertEqual(staff.post(f'/api/staff/groups/{cedar.id}/change/', {'action': 'remove', 'user_id': sam.id, 'reason': ''}, format='json').status_code, 400)
        r = staff.post(f'/api/staff/groups/{cedar.id}/change/', {'action': 'remove', 'user_id': sam.id, 'reason': 'Balance skills'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(MembershipHistory.objects.filter(group=cedar).count(), 2)
        alex = User.objects.get(first_name='Alex')
        staff.post(f'/api/staff/groups/{cedar.id}/change/', {'action': 'remove', 'user_id': alex.id, 'reason': 'Move'}, format='json')
        c = staff.post('/api/staff/groups/create/', {'name': 'Red', 'semester': '2026/27 S1', 'members': [sam.id, alex.id]}, format='json')
        self.assertEqual(c.status_code, 201, c.data)
        self.assertEqual(staff.post('/api/staff/groups/create/', {'name': 'X', 'semester': 'S', 'members': [sam.id]}, format='json').status_code, 400)
        self.assertEqual(len(staff.get('/api/staff/groups/').data['groups']), 2)

    # ---- student: questionnaire and peer review ----
    def test_formation_questionnaire(self):
        c = self.client_for(STUDENT)
        self.assertEqual(c.post('/api/student/formation/', {'skills': []}, format='json').status_code, 400)
        good = {'skills': ['Research'], 'availability': 'Morning', 'comment': 'Learn teamwork'}
        self.assertEqual(c.post('/api/student/formation/', good, format='json').status_code, 201)
        self.assertEqual(c.post('/api/student/formation/', good, format='json').status_code, 400)  # no resubmit

    def test_peer_review_is_validated_locked_and_staff_only(self):
        student, staff = self.client_for(STUDENT), self.client_for(STAFF)
        mates = student.get('/api/student/forms/').data['teammates']
        self.assertEqual(len(mates), 3)
        self.assertEqual(student.post('/api/student/peer-review/', {'reviews': []}, format='json').status_code, 400)
        reviews = [{'reviewee': m['id'], 'q1': 2, 'q2': 'na', 'comment': 'Private note'} for m in mates]
        self.assertEqual(student.post('/api/student/peer-review/', {'reviews': reviews}, format='json').status_code, 201)
        self.assertEqual(student.post('/api/student/peer-review/', {'reviews': reviews}, format='json').status_code, 400)  # locked
        self.assertIsNone(PeerReview.objects.filter(q2__isnull=False).first())  # 'na' stored as null
        data = staff.get('/api/staff/reviews/').data
        self.assertEqual(len(data['reviews']), 3)
        self.assertIn('Completed', [t['status'] for t in data['tracker']])

    # ---- staff: issues and flags ----
    def test_issue_lifecycle_requires_notes(self):
        staff = self.client_for(STAFF)
        issue = Issue.objects.first()
        self.assertEqual(staff.post(f'/api/staff/issues/{issue.id}/update/', {'note': '', 'status': 'Resolved'}, format='json').status_code, 400)
        self.assertEqual(staff.post(f'/api/staff/issues/{issue.id}/update/', {'note': 'Spoke to the group', 'status': 'Resolved'}, format='json').status_code, 200)
        issue.refresh_from_db()
        self.assertEqual(issue.status, 'Resolved')
        cedar = StudentGroup.objects.get(name='Cedar')
        bad = staff.post('/api/staff/issues/create/', {'group': cedar.id, 'category': 'conflict', 'description': ''}, format='json')
        self.assertEqual(bad.status_code, 400)
        ok = staff.post('/api/staff/issues/create/', {'group': cedar.id, 'category': 'conflict', 'description': 'Disagreement', 'follow_up': '2026-12-01'}, format='json')
        self.assertEqual(ok.status_code, 201, ok.data)
        self.assertEqual(len(staff.get('/api/staff/issues/').data['issues']), 2)

    def test_flags_low_ratings_and_incomplete(self):
        staff, student = self.client_for(STAFF), self.client_for(STUDENT)
        mates = student.get('/api/student/forms/').data['teammates']
        reviews = [{'reviewee': m['id'], 'q1': 1, 'q2': 1, 'comment': 'x'} for m in mates]
        student.post('/api/student/peer-review/', {'reviews': reviews}, format='json')
        types = {f['type'] for f in staff.get('/api/staff/flags/').data['flags']}
        self.assertIn('Possible unequal participation', types)
        self.assertIn('Incomplete task', types)
        self.assertIn('Open issue', types)

    # ---- deadline extensions ----
    def test_extension_changes_status_everywhere(self):
        staff = self.client_for(STAFF)
        form = Form.objects.get(kind='peer_review')
        jamie = User.objects.get(first_name='Jamie')
        before = staff.get('/api/staff/overview/').data['tasks'][1]
        self.assertEqual(before['pending'], 0)
        future = (timezone.now() + timedelta(days=7)).date().isoformat()
        self.assertEqual(staff.post('/api/staff/deadlines/extend/', {'form': form.id, 'user': jamie.id, 'until': future, 'reason': ''}, format='json').status_code, 400)
        self.assertEqual(staff.post('/api/staff/deadlines/extend/', {'form': form.id, 'user': jamie.id, 'until': '2020-01-01', 'reason': 'Late'}, format='json').status_code, 400)
        r = staff.post('/api/staff/deadlines/extend/', {'form': form.id, 'user': jamie.id, 'until': future, 'reason': 'Illness'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        after = staff.get('/api/staff/overview/').data['tasks'][1]
        self.assertEqual(after['pending'], 1)
        jamie_client = self.client_for(('jamie.reed@example.edu', 'Student-pass-2026!'))
        info = jamie_client.get('/api/student/forms/').data['review']
        self.assertTrue(info['extended'])
        self.assertFalse(info['overdue'])
        flags = staff.get('/api/staff/flags/').data['flags']
        self.assertFalse([f for f in flags if f['student'] == 'Jamie Reed' and f['type'] == 'Incomplete task'])
        self.assertEqual(Extension.objects.count(), 1)

    def test_extension_cannot_be_in_the_past(self):
        staff = self.client_for(STAFF)
        form = Form.objects.get(kind='peer_review')
        form.deadline = timezone.now() - timedelta(days=10)
        form.save()
        jamie = User.objects.get(first_name='Jamie')
        past = (timezone.now() - timedelta(days=2)).date().isoformat()  # after the old deadline, but still in the past
        r = staff.post('/api/staff/deadlines/extend/', {'form': form.id, 'user': jamie.id, 'until': past, 'reason': 'Late'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('future', ' '.join(r.data['errors']))
        self.assertEqual(Extension.objects.count(), 0)

    def test_form_builder(self):
        staff, student = self.client_for(STAFF), self.client_for(STUDENT)
        forms = {f['kind']: f for f in staff.get('/api/staff/forms/').data['forms']}
        review, formation = forms['peer_review'], forms['formation']
        self.assertFalse(review['locked'])
        self.assertTrue(formation['locked'])  # the seed already has two submissions
        body = lambda f, **kw: {'title': f['title'], 'deadline': f['deadline_date'], 'config': {**f['config'], **kw}}
        # validation
        self.assertEqual(staff.post(f"/api/staff/forms/{review['id']}/update/", body(review, q1=''), format='json').status_code, 400)
        self.assertEqual(staff.post(f"/api/staff/forms/{review['id']}/update/", {**body(review), 'deadline': '2020-01-01'}, format='json').status_code, 400)
        # unchanged deadline is accepted, edited prompt is shown to students
        r = staff.post(f"/api/staff/forms/{review['id']}/update/", body(review, q1='Effort in the sprint'), format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(student.get('/api/student/forms/').data['review']['config']['q1'], 'Effort in the sprint')
        # form with submissions: wording and title can change, answered options cannot be removed
        post = lambda f, payload: staff.post(f"/api/staff/forms/{f['id']}/update/", payload, format='json')
        self.assertEqual(post(formation, body(formation, q3='New prompt')).status_code, 200)
        self.assertEqual(post(formation, {**body(formation), 'title': 'Renamed questionnaire'}).status_code, 200)
        removed = post(formation, body(formation, skills=formation['config']['skills'][1:]))
        self.assertEqual(removed.status_code, 400)
        self.assertIn('cannot be removed', ' '.join(removed.data['errors']))
        self.assertEqual(post(formation, body(formation, skills=formation['config']['skills'] + ['Statistics'])).status_code, 200)
        # a form with answers still validates a changed past deadline
        self.assertEqual(post(formation, {**body(formation), 'deadline': '2020-01-01'}).status_code, 400)

    def test_custom_options_are_enforced_for_students(self):
        staff, student = self.client_for(STAFF), self.client_for(STUDENT)
        Form.objects.get(kind='formation').formationresponse_set.all().delete()  # unlock for this test
        f = [x for x in staff.get('/api/staff/forms/').data['forms'] if x['kind'] == 'formation'][0]
        cfg = {**f['config'], 'skills': ['Python', 'Design'], 'availability': ['Weekdays', 'Weekends']}
        self.assertEqual(staff.post(f"/api/staff/forms/{f['id']}/update/", {'title': f['title'], 'deadline': f['deadline_date'], 'config': cfg}, format='json').status_code, 200)
        bad = student.post('/api/student/formation/', {'skills': ['Research'], 'availability': 'Morning', 'comment': 'x'}, format='json')
        self.assertEqual(bad.status_code, 400)
        good = student.post('/api/student/formation/', {'skills': ['Python'], 'availability': 'Weekends', 'comment': 'x'}, format='json')
        self.assertEqual(good.status_code, 201, good.data)

    def test_staff_can_review_formation_responses(self):
        staff, student = self.client_for(STAFF), self.client_for(STUDENT)
        Form.objects.get(kind='formation')  # exists
        r = student.post('/api/student/formation/', {'skills': ['Research', 'Writing'], 'availability': 'Evening', 'comment': 'Teamwork'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        rows = {x['name']: x for x in staff.get('/api/staff/formation/').data['rows']}
        alex = rows['Alex Chen']
        self.assertEqual(alex['status'], 'Submitted')
        self.assertEqual(alex['skills'], 'Research, Writing')
        self.assertEqual(alex['availability'], 'Evening')
        self.assertEqual(alex['comment'], 'Teamwork')
        self.assertEqual(alex['group'], 'Cedar')
        self.assertEqual(student.get('/api/staff/formation/').status_code, 403)  # students cannot read responses
        skills = {m['name']: m['skills'] for g in staff.get('/api/staff/groups/').data['groups'] for m in g['members']}
        self.assertEqual(skills['Sam Patel'], 'Coding, Testing')  # skills also appear in group management

    def test_bulk_extension(self):
        staff = self.client_for(STAFF)
        form = Form.objects.get(kind='peer_review')
        ids = [u.id for u in User.objects.filter(first_name__in=['Jamie', 'Morgan', 'Sam'])]
        future = (timezone.now() + timedelta(days=7)).date().isoformat()
        url = '/api/staff/deadlines/extend/'
        self.assertEqual(staff.post(url, {'form': form.id, 'users': [], 'until': future, 'reason': 'x'}, format='json').status_code, 400)
        self.assertEqual(staff.post(url, {'form': form.id, 'users': ids, 'until': future, 'reason': ''}, format='json').status_code, 400)
        r = staff.post(url, {'form': form.id, 'users': ids, 'until': future, 'reason': 'Power cut'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['count'], 3)
        self.assertEqual(Extension.objects.filter(reason='Power cut').count(), 3)  # one record per student
        sooner = (timezone.now() + timedelta(days=2)).date().isoformat()
        bad = staff.post(url, {'form': form.id, 'users': ids, 'until': sooner, 'reason': 'x'}, format='json')
        self.assertEqual(bad.status_code, 400)
        self.assertIn('already has a deadline', ' '.join(bad.data['errors']))
        self.assertEqual(Extension.objects.count(), 3)  # all-or-nothing

    def test_statistics(self):
        staff, student = self.client_for(STAFF), self.client_for(STUDENT)
        self.assertEqual(student.get('/api/staff/stats/').status_code, 403)
        before = staff.get('/api/staff/stats/').data
        self.assertEqual(before['groups'][0]['group'], 'Cedar')
        self.assertIsNone(before['groups'][0]['avg_rating'])
        self.assertEqual(before['groups'][0]['reviews_done'], 0)
        self.assertEqual(before['totals']['ungrouped'], 0)
        mates = student.get('/api/student/forms/').data['teammates']
        student.post('/api/student/peer-review/', {'reviews': [{'reviewee': m['id'], 'q1': 4, 'q2': 2, 'comment': 'x'} for m in mates]}, format='json')
        after = staff.get('/api/staff/stats/').data['groups'][0]
        self.assertEqual(after['avg_rating'], 3.0)
        self.assertEqual(after['reviews_done'], 1)
        self.assertEqual(after['reviews_expected'], 4)

    def test_suggest_groups_balances_skills_and_creates_nothing(self):
        staff, student = self.client_for(STAFF), self.client_for(STUDENT)
        form = Form.objects.get(kind='formation')
        for first, skill in (('Anna', 'Coding'), ('Bob', 'Coding'), ('Cara', 'Writing'), ('Dan', 'Writing')):
            u = User.objects.create_user(f'{first.lower()}@example.edu', f'{first.lower()}@example.edu', 'Student-pass-2026!',
                                         first_name=first, last_name='Test', role='student')
            FormationResponse.objects.create(form=form, user=u, skills=skill, availability='Morning', comment='x')
        User.objects.create_user('eve@example.edu', 'eve@example.edu', 'Student-pass-2026!', first_name='Eve', last_name='Test', role='student')
        url = '/api/staff/groups/suggest/'
        self.assertEqual(student.post(url, {'size': 2}, format='json').status_code, 403)
        self.assertEqual(staff.post(url, {'size': 1}, format='json').status_code, 400)
        self.assertEqual(staff.post(url, {'size': 8}, format='json').status_code, 400)  # not enough students
        r = staff.post(url, {'size': 2}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(len(r.data['groups']), 2)
        for g in r.data['groups']:
            self.assertEqual(len(g['members']), 2)
            self.assertEqual(set(g['skills']), {'Coding', 'Writing'})  # skills are spread across the groups
        self.assertEqual(r.data['not_included'], ['Eve Test'])
        self.assertEqual(StudentGroup.objects.count(), 1)  # suggestions never create groups
