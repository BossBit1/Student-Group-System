from datetime import datetime
from django.core.management.base import BaseCommand
from django.utils import timezone
from core.models import *


class Command(BaseCommand):
    help = 'Create demo data (safe to run once).'

    def handle(self, *args, **opts):
        if User.objects.exists():
            return self.stdout.write('Data already exists.')
        aware = lambda y, m, d, h=17: timezone.make_aware(datetime(y, m, d, h))
        staff = User.objects.create_user('morgan.lee@example.edu', 'morgan.lee@example.edu', 'Staff-pass-2026!',
                                         first_name='Morgan', last_name='Lee', role='staff', is_staff=True)
        people = [('Alex', 'Chen', 'S10428', 'Coordinator · Research'), ('Sam', 'Patel', 'S10429', 'Prototype lead · Coding'),
                  ('Jamie', 'Reed', 'S10430', 'Recorder · Writing, testing'), ('Morgan', 'Okafor', 'S10431', 'Design lead · Visual design')]
        group = StudentGroup.objects.create(name='Cedar', semester='2026/27 S1')
        students = []
        for f, l, sid, r in people:
            e = f'{f.lower()}.{l.lower()}@example.edu'
            u = User.objects.create_user(e, e, 'Student-pass-2026!', first_name=f, last_name=l, student_id=sid)
            Membership.objects.create(group=group, user=u, role_text=r)
            students.append(u)
        MembershipHistory.objects.create(group=group, changed_by=staff, old_members='No members',
            new_members=', '.join(u.get_full_name() for u in students), reason='Group created')
        formation = Form.objects.create(kind='formation', title='DES201 · Formation questionnaire', deadline=aware(2026, 9, 20))
        Form.objects.create(kind='peer_review', title='Prototype sprint · Peer review', deadline=aware(2026, 11, 13))
        FormationResponse.objects.create(form=formation, user=students[1], skills='Coding, Testing', availability='Afternoon',
                                         comment='I want to build a working prototype.')
        FormationResponse.objects.create(form=formation, user=students[3], skills='Visual design, Writing', availability='Morning',
                                         comment='I want to improve my design portfolio.')
        Issue.objects.create(group=group, student=students[0], category='unequal participation', owner=staff,
            description='Unequal participation flagged for Prototype sprint.', follow_up=datetime(2026, 11, 18).date())
        self.stdout.write('Seeded. Staff: morgan.lee@example.edu / Staff-pass-2026!  Student: alex.chen@example.edu / Student-pass-2026!')
