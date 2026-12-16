import csv
import io
import random
import re
from datetime import datetime, time
from django.utils.dateparse import parse_date
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.http import HttpResponse
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response
from .models import Form, FormationResponse, Issue, Extension, IssueNote, Membership, MembershipHistory, PeerReview, StudentGroup, User


class IsStaff(BasePermission):
    """Role-based access control: only staff accounts pass."""
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == 'staff'


class IsStudent(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == 'student'


@api_view(['POST'])
@permission_classes([AllowAny])
def login(request):
    email = (request.data.get('email') or '').strip().lower()
    user = authenticate(username=email, password=request.data.get('password') or '')
    if not user:  # generic message: do not reveal whether the email exists
        return Response({'error': 'Email or password not recognised. Check them and try again.'}, status=401)
    token, _ = Token.objects.get_or_create(user=user)
    return Response({'token': token.key, 'role': user.role, 'name': user.get_full_name()})


@api_view(['POST'])
@permission_classes([AllowAny])
def signup(request):
    d, errors = request.data, []
    for key in ('first_name', 'last_name', 'email', 'student_id'):
        if not (d.get(key) or '').strip():
            errors.append(f"{key.replace('_', ' ')} is required.")
    email = (d.get('email') or '').strip().lower()
    if email and not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
        errors.append('Enter a valid email address.')
    pw = d.get('password') or ''
    if not re.search(r'\d', pw) or not re.search(r'[^A-Za-z0-9]', pw):
        errors.append('Password needs a number and a symbol.')
    try:
        validate_password(pw)  # 12+ characters, not a common password
    except ValidationError as e:
        errors += list(e.messages)
    if pw != d.get('confirm'):
        errors.append('Passwords do not match.')
    if not d.get('terms'):
        errors.append('You must agree to the privacy notice and terms.')
    if email and User.objects.filter(username=email).exists():
        errors.append('An account with that email already exists.')
    if errors:
        return Response({'errors': errors}, status=400)
    User.objects.create_user(username=email, email=email, password=pw, first_name=d['first_name'].strip(),
                             last_name=d['last_name'].strip(), student_id=d['student_id'].strip(), role='student')
    return Response({'ok': True}, status=201)


def _counts(form, total):
    done_ids = set(form.formationresponse_set.values_list('user_id', flat=True) if form.kind == 'formation'
                   else form.peerreview_set.values_list('reviewer_id', flat=True))
    pending = overdue = 0
    for s in User.objects.filter(role='student').exclude(id__in=done_ids):
        if timezone.now() > effective_deadline(form, s): overdue += 1
        else: pending += 1
    return {'title': form.title, 'submitted': len(done_ids), 'pending': pending, 'overdue': overdue}


@api_view(['GET'])
@permission_classes([IsStaff])
def staff_overview(request):
    total = User.objects.filter(role='student').count()
    open_issues = Issue.objects.exclude(status='Resolved').select_related('group')
    return Response({
        'students': total,
        'groups': Membership.objects.values('group').distinct().count(),
        'groups_needing_attention': open_issues.values('group').distinct().count(),
        'tasks': [_counts(f, total) for f in Form.objects.all()],
        'issues': [{'id': i.id, 'group': i.group.name, 'category': i.category, 'status': i.status} for i in open_issues],
    })


@api_view(['GET'])
@permission_classes([IsStudent])
def student_home(request):
    me = Membership.objects.filter(user=request.user, active=True).select_related('group').first()
    tasks = []
    for f in Form.objects.all():
        done = (f.formationresponse_set.filter(user=request.user).exists() if f.kind == 'formation'
                else f.peerreview_set.filter(reviewer=request.user).exists())
        dl = effective_deadline(f, request.user)
        tasks.append({'title': f.title, 'deadline': dl,
                      'status': 'Submitted' if done else ('Overdue' if timezone.now() > dl else 'Pending')})
    if not me:
        return Response({'group': None, 'members': [], 'tasks': tasks})
    members = [{'name': m.user.get_full_name(), 'role': m.role_text}
               for m in Membership.objects.filter(group=me.group, active=True).select_related('user')]
    return Response({'group': me.group.name, 'members': members, 'tasks': tasks})


# ---------- staff: group management ----------
def _names(group):
    people = Membership.objects.filter(group=group, active=True).select_related('user').order_by('user__first_name')
    return ', '.join(m.user.get_full_name() for m in people) or 'No members'


@api_view(['GET'])
@permission_classes([IsStaff])
def staff_groups(request):
    in_group = Membership.objects.filter(active=True).values_list('user_id', flat=True)
    free = User.objects.filter(role='student').exclude(id__in=in_group).order_by('first_name')
    skills = {r.user_id: r.skills for r in FormationResponse.objects.filter(form__kind='formation')}
    groups = []
    for g in StudentGroup.objects.all():
        groups.append({
            'id': g.id, 'name': g.name, 'semester': g.semester,
            'members': [{'id': m.user_id, 'name': m.user.get_full_name(), 'role': m.role_text, 'skills': skills.get(m.user_id, '')}
                        for m in Membership.objects.filter(group=g, active=True).select_related('user')],
            'history': [{'id': h.id, 'when': h.changed_at, 'old': h.old_members, 'new': h.new_members, 'reason': h.reason}
                        for h in g.membershiphistory_set.order_by('-changed_at')],
        })
    return Response({'groups': groups, 'available': [{'id': u.id, 'name': u.get_full_name(), 'skills': skills.get(u.id, '')} for u in free]})


@api_view(['GET'])
@permission_classes([IsStaff])
def export_group_roster(request):
    """Download the current active group memberships as a spreadsheet-friendly CSV."""
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(['group', 'semester', 'first_name', 'last_name', 'email', 'student_id', 'role'])
    memberships = Membership.objects.filter(active=True, user__role='student').select_related('group', 'user').order_by(
        'group__semester', 'group__name', 'user__last_name', 'user__first_name')
    for membership in memberships:
        user = membership.user
        writer.writerow([membership.group.name, membership.group.semester, user.first_name, user.last_name,
                         user.email, user.student_id, membership.role_text])
    response = HttpResponse('\ufeff' + output.getvalue(), content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="group-roster.csv"'
    return response


@api_view(['POST'])
@permission_classes([IsStaff])
def import_students(request):
    """Import a roster CSV atomically. Passwords are provided as initial credentials and never returned."""
    content = request.data.get('csv') or ''
    if not isinstance(content, str) or not content.strip():
        return Response({'errors': ['Choose a CSV file to import.']}, status=400)
    try:
        reader = csv.DictReader(io.StringIO(content.lstrip('\ufeff')))
        required = {'first_name', 'last_name', 'email', 'student_id', 'initial_password'}
        headers = {str(h or '').strip().lower() for h in (reader.fieldnames or [])}
        if not required.issubset(headers):
            return Response({'errors': ['CSV needs these columns: first_name, last_name, email, student_id, initial_password.']}, status=400)
        rows = list(reader)
    except (csv.Error, UnicodeError):
        return Response({'errors': ['Could not read this CSV file. Check its format.']}, status=400)
    if not rows:
        return Response({'errors': ['The CSV has a header but no student rows.']}, status=400)
    if len(rows) > 500:
        return Response({'errors': ['Import up to 500 students at a time.']}, status=400)

    errors, clean, emails, student_ids = [], [], set(), set()
    for line, row in enumerate(rows, start=2):
        row = {str(k or '').strip().lower(): (v or '').strip() for k, v in row.items()}
        first, last = row.get('first_name', ''), row.get('last_name', '')
        email, sid, password = row.get('email', '').lower(), row.get('student_id', ''), row.get('initial_password', '')
        prefix = f'Row {line}: '
        if not first or not last: errors.append(prefix + 'first and last name are required.')
        if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email): errors.append(prefix + 'enter a valid email address.')
        if email and (email in emails or User.objects.filter(username=email).exists()): errors.append(prefix + 'email is duplicated or already registered.')
        if not sid: errors.append(prefix + 'student ID is required.')
        if sid and (sid in student_ids or User.objects.filter(student_id=sid).exists()): errors.append(prefix + 'student ID is duplicated or already registered.')
        if len(password) < 12 or not re.search(r'\d', password) or not re.search(r'[^A-Za-z0-9]', password):
            errors.append(prefix + 'initial password must be at least 12 characters and include a number and symbol.')
        else:
            try: validate_password(password, User(username=email, email=email, first_name=first, last_name=last))
            except ValidationError as e: errors.extend(prefix + message for message in e.messages)
        emails.add(email); student_ids.add(sid)
        clean.append((first, last, email, sid, password))
    if errors:
        return Response({'errors': errors[:50], 'error_count': len(errors)}, status=400)
    with transaction.atomic():
        for first, last, email, sid, password in clean:
            User.objects.create_user(username=email, email=email, password=password,
                                     first_name=first, last_name=last, student_id=sid, role='student')
    return Response({'ok': True, 'imported': len(clean)}, status=201)


@api_view(['POST'])
@permission_classes([IsStaff])
def create_group(request):
    name = (request.data.get('name') or '').strip()
    semester = (request.data.get('semester') or '').strip()
    ids = request.data.get('members') or []
    errors = []
    if not name: errors.append('Group name is required.')
    if not semester: errors.append('Semester is required.')
    if len(ids) < 2: errors.append('Select at least 2 students.')
    students = User.objects.filter(role='student', id__in=ids)
    if Membership.objects.filter(active=True, user__in=students).exists():
        errors.append('A selected student is already in a group.')
    if errors:
        return Response({'errors': errors}, status=400)
    with transaction.atomic():
        g = StudentGroup.objects.create(name=name, semester=semester)
        for s in students:
            Membership.objects.create(group=g, user=s)
        MembershipHistory.objects.create(group=g, changed_by=request.user, old_members='No members',
                                         new_members=_names(g), reason='Group created')
    return Response({'ok': True, 'message': f'{name} was created with {students.count()} members.'}, status=201)


@api_view(['POST'])
@permission_classes([IsStaff])
def create_suggested_groups(request):
    """Commit a reviewed group plan in one transaction to avoid partial cohort allocation."""
    groups = request.data.get('groups')
    semester = (request.data.get('semester') or '').strip()
    if not isinstance(groups, list) or not groups:
        return Response({'errors': ['Review and submit at least one group.']}, status=400)
    if not semester:
        return Response({'errors': ['Semester is required.']}, status=400)
    errors, names, assigned = [], set(), set()
    prepared = []
    for index, item in enumerate(groups, start=1):
        item = item if isinstance(item, dict) else {}
        name = str(item.get('name') or '').strip()
        ids = item.get('members')
        if not name: errors.append(f'Group {index}: enter a group name.')
        elif name.lower() in names or StudentGroup.objects.filter(name__iexact=name, semester=semester).exists():
            errors.append(f'Group {index}: “{name}” duplicates a group in this semester.')
        names.add(name.lower())
        if not isinstance(ids, list) or len(ids) < 2:
            errors.append(f'Group {index}: at least 2 students are required.')
            continue
        try: member_ids = {int(uid) for uid in ids}
        except (TypeError, ValueError):
            errors.append(f'Group {index}: invalid student selection.')
            continue
        if len(member_ids) != len(ids): errors.append(f'Group {index}: a student is listed more than once.')
        if assigned.intersection(member_ids): errors.append(f'Group {index}: a student appears in more than one suggested group.')
        assigned.update(member_ids)
        students = list(User.objects.filter(id__in=member_ids, role='student'))
        if len(students) != len(member_ids): errors.append(f'Group {index}: one or more selected students no longer exist.')
        if Membership.objects.filter(user_id__in=member_ids, active=True).exists(): errors.append(f'Group {index}: one or more students are already in a group.')
        prepared.append((name, students))
    if errors:
        return Response({'errors': errors}, status=400)
    with transaction.atomic():
        for name, students in prepared:
            group = StudentGroup.objects.create(name=name, semester=semester)
            Membership.objects.bulk_create([Membership(group=group, user=student) for student in students])
            MembershipHistory.objects.create(group=group, changed_by=request.user, old_members='No members',
                new_members=_names(group), reason='Group created from reviewed cohort suggestion')
    return Response({'ok': True, 'count': len(prepared)}, status=201)


@api_view(['POST'])
@permission_classes([IsStaff])
def change_membership(request, group_id):
    g = StudentGroup.objects.filter(id=group_id).first()
    action = request.data.get('action')
    reason = (request.data.get('reason') or '').strip()
    user = User.objects.filter(role='student', id=request.data.get('user_id')).first()
    if not g: return Response({'errors': ['Group not found.']}, status=404)
    if not reason: return Response({'errors': ['A reason is required for every membership change.']}, status=400)
    if not user or action not in ('add', 'remove'): return Response({'errors': ['Choose a student and an action.']}, status=400)
    old = _names(g)
    with transaction.atomic():
        if action == 'remove':
            if not Membership.objects.filter(group=g, user=user, active=True).update(active=False):
                return Response({'errors': ['That student is not in this group.']}, status=400)
        else:
            if Membership.objects.filter(user=user, active=True).exists():
                return Response({'errors': ['That student is already in a group.']}, status=400)
            Membership.objects.create(group=g, user=user)
        MembershipHistory.objects.create(group=g, changed_by=request.user, old_members=old, new_members=_names(g), reason=reason)
    return Response({'ok': True})


# ---------- student: formation questionnaire and peer review ----------
SKILLS = ['Research', 'Coding', 'Writing', 'Visual design', 'Testing', 'Project management']


def _my_group(user):
    m = Membership.objects.filter(user=user, active=True).select_related('group').first()
    return m.group if m else None


@api_view(['GET'])
@permission_classes([IsStudent])
def student_forms(request):
    me = request.user
    formation = Form.objects.filter(kind='formation').first()
    review = Form.objects.filter(kind='peer_review').first()
    g = _my_group(me)
    mates = []
    if g:
        mates = [{'id': m.user_id, 'name': m.user.get_full_name()}
                 for m in Membership.objects.filter(group=g, active=True).exclude(user=me).select_related('user')]

    def info(f, done):
        if not f: return None
        dl = effective_deadline(f, me)
        return {'id': f.id, 'title': f.title, 'deadline': dl, 'extended': dl > f.deadline, 'submitted': done,
                'overdue': (not done) and timezone.now() > dl, 'config': form_config(f)}
    return Response({
        'formation': info(formation, bool(formation) and formation.formationresponse_set.filter(user=me).exists()),
        'review': info(review, bool(review) and review.peerreview_set.filter(reviewer=me).exists()),
        'teammates': mates, 'group': g.name if g else None, 'skills': SKILLS})


@api_view(['POST'])
@permission_classes([IsStudent])
def submit_formation(request):
    f = Form.objects.filter(kind='formation').first()
    cfg = form_config(f) if f else DEFAULT_CONFIG['formation']
    skills = [s for s in (request.data.get('skills') or []) if s in cfg['skills']]
    availability = request.data.get('availability') or ''
    comment = (request.data.get('comment') or '').strip()
    errors = []
    if not f: errors.append('No questionnaire is available.')
    if not skills: errors.append('Select at least one skill.')
    if availability not in cfg['availability']: errors.append('Choose when you are usually available.')
    if not comment: errors.append('Enter a short response.')
    if len(comment) > 500: errors.append('Your response must be 500 characters or fewer.')
    if f and f.formationresponse_set.filter(user=request.user).exists():
        errors.append('You have already submitted this questionnaire.')
    if errors:
        return Response({'errors': errors}, status=400)
    FormationResponse.objects.create(form=f, user=request.user, skills=', '.join(skills),
                                     availability=availability, comment=comment)
    return Response({'ok': True}, status=201)


@api_view(['POST'])
@permission_classes([IsStudent])
def submit_review(request):
    f = Form.objects.filter(kind='peer_review').first()
    g = _my_group(request.user)
    if not f or not g:
        return Response({'errors': ['No peer review is available for you.']}, status=400)
    if f.peerreview_set.filter(reviewer=request.user).exists():
        return Response({'errors': ['You have already submitted. Submitted reviews cannot be edited.']}, status=400)
    mates = {m.user_id: m.user for m in Membership.objects.filter(group=g, active=True)
             .exclude(user=request.user).select_related('user')}
    by_id = {}
    for item in request.data.get('reviews') or []:
        try: by_id[int(item.get('reviewee'))] = item
        except (TypeError, ValueError): pass
    errors, rows = [], []
    for uid, person in mates.items():
        item = by_id.get(uid) or {}
        name = person.get_full_name()
        q1, q2 = item.get('q1'), item.get('q2')
        comment = (item.get('comment') or '').strip()
        for label, q in (('question 1', q1), ('question 2', q2)):
            if q not in (1, 2, 3, 4, 5, 'na'):
                errors.append(f'{name}: choose a rating or Not observed for {label}.')
        if not comment: errors.append(f'{name}: a private comment is required.')
        if len(comment) > 1000: errors.append(f'{name}: comment must be 1,000 characters or fewer.')
        rows.append(PeerReview(form=f, reviewer=request.user, reviewee=person, comment=comment,
                               q1=q1 if isinstance(q1, int) else None, q2=q2 if isinstance(q2, int) else None))
    if errors:
        return Response({'errors': errors}, status=400)
    with transaction.atomic():
        PeerReview.objects.bulk_create(rows)
    return Response({'ok': True}, status=201)


@api_view(['GET'])
@permission_classes([IsStaff])
def staff_reviews(request):
    """Peer comments are readable by staff only (students have no endpoint for them)."""
    f = Form.objects.filter(kind='peer_review').first()
    if not f:
        return Response({'title': None, 'tracker': [], 'reviews': []})
    now = timezone.now()
    done = set(f.peerreview_set.values_list('reviewer_id', flat=True))
    tracker = []
    for m in Membership.objects.filter(active=True).select_related('user', 'group'):
        dl = effective_deadline(f, m.user)
        tracker.append({'student': m.user.get_full_name(), 'group': m.group.name, 'due': dl, 'extended': dl > f.deadline,
                        'status': 'Completed' if m.user_id in done else ('Overdue' if now > dl else 'Pending')})
    reviews = [{'id': r.id, 'reviewer': r.reviewer.get_full_name(), 'about': r.reviewee.get_full_name(),
                'q1': r.q1, 'q2': r.q2, 'comment': r.comment, 'when': r.submitted_at}
               for r in f.peerreview_set.select_related('reviewer', 'reviewee').order_by('-submitted_at')]
    return Response({'title': f.title, 'tracker': tracker, 'reviews': reviews})


# ---------- staff: issue records ----------
CATEGORIES = ('unequal participation', 'conflict')
STATUSES = ('Open', 'In progress', 'Resolved')


def _issue_json(i):
    return {'id': i.id, 'group': i.group.name, 'student': i.student.get_full_name() if i.student else '',
            'category': i.category, 'description': i.description, 'status': i.status,
            'owner': i.owner.get_full_name() if i.owner else '', 'follow_up': i.follow_up,
            'created': i.created_at,
            'notes': [{'id': n.id, 'author': n.author.get_full_name(), 'note': n.note, 'when': n.created_at}
                      for n in i.issuenote_set.select_related('author').order_by('created_at')]}


@api_view(['GET'])
@permission_classes([IsStaff])
def staff_issues(request):
    issues = Issue.objects.select_related('group', 'student', 'owner').order_by('-created_at')
    groups = [{'id': g.id, 'name': g.name,
               'members': [{'id': m.user_id, 'name': m.user.get_full_name()}
                           for m in Membership.objects.filter(group=g, active=True).select_related('user')]}
              for g in StudentGroup.objects.all()]
    return Response({'issues': [_issue_json(i) for i in issues], 'groups': groups})


@api_view(['POST'])
@permission_classes([IsStaff])
def create_issue(request):
    d, errors = request.data, []
    g = StudentGroup.objects.filter(id=d.get('group') or 0).first()
    student = None
    if not g: errors.append('Choose a group.')
    if d.get('category') not in CATEGORIES: errors.append('Choose a category.')
    description = (d.get('description') or '').strip()
    if not description: errors.append('Describe the issue.')
    if g and d.get('student'):
        student = User.objects.filter(id=d['student'], membership__group=g, membership__active=True).first()
        if not student: errors.append('That student is not an active member of the group.')
    follow_up = None
    if d.get('follow_up'):
        follow_up = parse_date(d['follow_up'])
        if not follow_up: errors.append('Enter a valid follow-up date.')
    if errors:
        return Response({'errors': errors}, status=400)
    i = Issue.objects.create(group=g, student=student, category=d['category'], description=description,
                             owner=request.user, follow_up=follow_up)
    IssueNote.objects.create(issue=i, author=request.user, note='Issue recorded.')
    return Response({'ok': True}, status=201)


@api_view(['POST'])
@permission_classes([IsStaff])
def update_issue(request, issue_id):
    """Every update needs a dated staff note, so resolving always leaves a resolution note."""
    i = Issue.objects.filter(id=issue_id).first()
    if not i: return Response({'errors': ['Issue not found.']}, status=404)
    note = (request.data.get('note') or '').strip()
    status = request.data.get('status') or i.status
    errors = []
    if not note: errors.append('A staff note is required (describe the action, support or resolution).')
    if status not in STATUSES: errors.append('Choose a valid status.')
    if errors: return Response({'errors': errors}, status=400)
    with transaction.atomic():
        IssueNote.objects.create(issue=i, author=request.user, note=note)
        if status != i.status:
            i.status = status
            i.save(update_fields=['status'])
    return Response({'ok': True})


# ---------- staff: automatic flags (evidence for staff decisions, never automatic conclusions) ----------
@api_view(['GET'])
@permission_classes([IsStaff])
def staff_flags(request):
    now = timezone.now()
    late_forms = list(Form.objects.filter(kind='peer_review'))
    flags = []
    for g in StudentGroup.objects.all():
        for m in Membership.objects.filter(group=g, active=True).select_related('user'):
            u = m.user
            base = {'group': g.name, 'group_id': g.id, 'student': u.get_full_name(), 'student_id': u.id, 'recordable': True}
            vals = [v for r in PeerReview.objects.filter(reviewee=u) for v in (r.q1, r.q2) if v is not None]
            if len(vals) >= 2 and sum(vals) / len(vals) < 2.5:
                flags.append({**base, 'type': 'Possible unequal participation', 'category': 'unequal participation',
                              'detail': f'Average peer rating {sum(vals) / len(vals):.1f} / 5 from {len(vals)} ratings.'})
            for f in late_forms:
                if now > effective_deadline(f, u) and not f.peerreview_set.filter(reviewer=u).exists():
                    flags.append({**base, 'type': 'Incomplete task', 'category': 'unequal participation',
                                  'detail': f'{f.title} not submitted after its deadline.'})
    for i in Issue.objects.exclude(status='Resolved').select_related('group', 'student'):
        flags.append({'group': i.group.name, 'group_id': i.group_id, 'student': i.student.get_full_name() if i.student else '',
                      'student_id': i.student_id, 'type': 'Open issue', 'category': i.category, 'recordable': False,
                      'detail': f'I-{i.id:03d} · {i.status} · {i.description}'})
    return Response({'flags': flags})


# ---------- deadline extensions ----------
def effective_deadline(form, user):
    """The form deadline, or the student's later staff-approved extension if there is one."""
    ext = Extension.objects.filter(form=form, user=user).order_by('-until').first()
    return max(form.deadline, ext.until) if ext else form.deadline


@api_view(['GET'])
@permission_classes([IsStaff])
def staff_deadlines(request):
    now = timezone.now()
    students = list(User.objects.filter(role='student').order_by('first_name'))
    out = []
    for f in Form.objects.all():
        done = set(f.formationresponse_set.values_list('user_id', flat=True) if f.kind == 'formation'
                   else f.peerreview_set.values_list('reviewer_id', flat=True))
        rows = []
        for s in students:
            dl = effective_deadline(f, s)
            rows.append({'id': s.id, 'name': s.get_full_name(), 'due': dl, 'extended': dl > f.deadline,
                         'status': 'Submitted' if s.id in done else ('Overdue' if now > dl else 'Pending')})
        out.append({'id': f.id, 'title': f.title, 'deadline': f.deadline, 'students': rows})
    return Response({'forms': out})


@api_view(['POST'])
@permission_classes([IsStaff])
def extend_deadline(request):
    """Extend one form's deadline for one or many students; one Extension record is kept per student."""
    d, errors, new = request.data, [], None
    f = Form.objects.filter(id=d.get('form') or 0).first()
    ids = d.get('users') if isinstance(d.get('users'), list) else ([d['user']] if d.get('user') else [])
    students = list(User.objects.filter(role='student', id__in=ids))
    until = parse_date(d.get('until') or '')
    reason = (d.get('reason') or '').strip()
    if not f: errors.append('Choose a questionnaire or review.')
    if not students: errors.append('Select at least one student.')
    if not until: errors.append('Choose a new deadline date.')
    if not reason: errors.append('A reason is required for every extension.')
    if f and students and until:
        new = timezone.make_aware(datetime.combine(until, time(17, 0)))
        if new <= timezone.now():
            errors.append('The new deadline must be in the future.')
        else:
            for s in students:
                if new <= effective_deadline(f, s):
                    errors.append(f'{s.get_full_name()} already has a deadline on or after that date.')
    if errors:
        return Response({'errors': errors}, status=400)
    with transaction.atomic():
        for s in students:
            Extension.objects.create(form=f, user=s, until=new, reason=reason, extended_by=request.user)
    return Response({'ok': True, 'count': len(students)}, status=201)


# ---------- staff: question builder ----------
DEFAULT_CONFIG = {
    'formation': {'q1': 'Skills you are confident in (select all that apply)', 'skills': SKILLS,
                  'q2': 'When are you usually available?', 'availability': ['Morning', 'Afternoon', 'Evening'],
                  'q3': 'What do you want to get from group work?'},
    'peer_review': {'q1': "Contribution to the team's work", 'q2': 'Reliability and communication', 'q3': 'Your private comment'},
}
LABELS = {'q1': 'Question 1', 'q2': 'Question 2', 'q3': 'Question 3', 'skills': 'Skill options', 'availability': 'Availability options'}


def form_config(f):
    return {**DEFAULT_CONFIG[f.kind], **(f.config or {})}


def _response_count(f):
    return (f.formationresponse_set.count() if f.kind == 'formation'
            else f.peerreview_set.values('reviewer').distinct().count())


@api_view(['GET'])
@permission_classes([IsStaff])
def staff_forms(request):
    out = []
    for f in Form.objects.all():
        n = _response_count(f)
        out.append({'id': f.id, 'kind': f.kind, 'title': f.title, 'deadline': f.deadline,
                    'deadline_date': timezone.localtime(f.deadline).date().isoformat(),
                    'config': form_config(f), 'responses': n, 'locked': n > 0})
    return Response({'forms': out})


@api_view(['POST'])
@permission_classes([IsStaff])
def update_form(request, form_id):
    f = Form.objects.filter(id=form_id).first()
    if not f: return Response({'errors': ['Form not found.']}, status=404)
    d, errors = request.data, []
    title = (d.get('title') or '').strip()
    if not title: errors.append('Title is required.')
    new_deadline = f.deadline
    day = parse_date(d.get('deadline') or '')
    if not day:
        errors.append('Choose a valid deadline date.')
    elif day != timezone.localtime(f.deadline).date():
        new_deadline = timezone.make_aware(datetime.combine(day, time(17, 0)))
        if new_deadline <= timezone.now(): errors.append('A changed deadline must be in the future.')
    old, sent, new_cfg = form_config(f), d.get('config') or {}, {}
    for key, current in old.items():
        val = sent.get(key, current)
        if isinstance(current, list):
            items = []
            for x in (val if isinstance(val, list) else []):
                x = str(x).strip()
                if x and x not in items: items.append(x)
            if len(items) < 2: errors.append(f'{LABELS[key]}: provide at least 2 different options.')
            val = items
        else:
            val = str(val).strip()
            if not val: errors.append(f'{LABELS[key]}: the prompt cannot be empty.')
            if len(val) > 200: errors.append(f'{LABELS[key]}: keep the prompt under 200 characters.')
        new_cfg[key] = val
    if _response_count(f):  # students have answered: wording may change, answered options may not disappear
        for key, current in old.items():
            if isinstance(current, list):
                removed = [x for x in current if x not in new_cfg[key]]
                if removed:
                    errors.append(f"{LABELS[key]}: students have already answered, so these options cannot be removed: {', '.join(removed)}.")
    if errors:
        return Response({'errors': errors}, status=400)
    f.title, f.deadline, f.config = title, new_deadline, new_cfg
    f.save()
    return Response({'ok': True})


# ---------- staff: formation questionnaire responses ----------
@api_view(['GET'])
@permission_classes([IsStaff])
def staff_formation(request):
    """Staff-only view of what students answered, used to balance groups manually."""
    f = Form.objects.filter(kind='formation').first()
    if not f:
        return Response({'title': None, 'rows': []})
    now = timezone.now()
    answers = {r.user_id: r for r in f.formationresponse_set.all()}
    groups = {m.user_id: m.group.name for m in Membership.objects.filter(active=True).select_related('group')}
    rows = []
    for u in User.objects.filter(role='student').order_by('first_name'):
        r = answers.get(u.id)
        rows.append({'id': u.id, 'name': u.get_full_name(), 'group': groups.get(u.id, ''),
                     'status': 'Submitted' if r else ('Overdue' if now > effective_deadline(f, u) else 'Pending'),
                     'skills': r.skills if r else '', 'availability': r.availability if r else '',
                     'comment': r.comment if r else '', 'when': r.submitted_at if r else None})
    return Response({'title': f.title, 'rows': rows})


# ---------- staff: statistics ----------
@api_view(['GET'])
@permission_classes([IsStaff])
def staff_stats(request):
    forms = list(Form.objects.filter(kind='peer_review'))
    rows = []
    for g in StudentGroup.objects.all():
        members = list(Membership.objects.filter(group=g, active=True))
        uids = [m.user_id for m in members]
        vals = [v for r in PeerReview.objects.filter(reviewee_id__in=uids) for v in (r.q1, r.q2) if v is not None]
        done = sum(1 for f in forms for u in uids if f.peerreview_set.filter(reviewer_id=u).exists())
        rows.append({'group': g.name, 'members': len(members),
                     'avg_rating': round(sum(vals) / len(vals), 1) if vals else None,
                     'reviews_done': done, 'reviews_expected': len(members) * len(forms),
                     'open_issues': Issue.objects.filter(group=g).exclude(status='Resolved').count(),
                     'membership_changes': max(g.membershiphistory_set.count() - 1, 0)})
    students = User.objects.filter(role='student').count()
    grouped = Membership.objects.filter(active=True).values('user').distinct().count()
    return Response({'groups': rows, 'totals': {
        'students': students, 'grouped': grouped, 'ungrouped': students - grouped,
        'formation_submitted': FormationResponse.objects.filter(form__kind='formation').count(),
        'open_issues': Issue.objects.exclude(status='Resolved').count()}})


# ---------- staff: suggested groups (staff review and confirm; nothing is created here) ----------
@api_view(['POST'])
@permission_classes([IsStaff])
def suggest_groups(request):
    try: size = int(request.data.get('size'))
    except (TypeError, ValueError): size = 0
    strategy = request.data.get('strategy') or 'skills'
    if size < 2 or size > 8:
        return Response({'errors': ['Group size must be between 2 and 8.']}, status=400)
    if strategy not in ('skills', 'alphabetical', 'random'):
        return Response({'errors': ['Choose skills-balanced, alphabetical or random assignment.']}, status=400)
    in_group = set(Membership.objects.filter(active=True).values_list('user_id', flat=True))
    answers = {r.user_id: r for r in FormationResponse.objects.filter(form__kind='formation')}
    free = [u for u in User.objects.filter(role='student').order_by('first_name') if u.id not in in_group]
    pool = [u for u in free if u.id in answers]
    skipped = [u.get_full_name() for u in free if u.id not in answers]
    if len(pool) < size:
        return Response({'errors': ['Not enough ungrouped students with a completed questionnaire for that group size.']}, status=400)
    skills = lambda u: {x.strip() for x in answers[u.id].skills.split(',') if x.strip()}
    # Include everyone while keeping each proposed group at least two people.
    group_count = (len(pool) + size - 1) // size
    base_size, extra = divmod(len(pool), group_count)
    groups = [{'members': [], 'skills': set(), 'capacity': base_size + (i < extra)} for i in range(group_count)]
    if strategy == 'random':
        random.shuffle(pool)
    elif strategy == 'alphabetical':
        pool.sort(key=lambda u: (u.last_name.lower(), u.first_name.lower(), u.id))
    else:
        pool.sort(key=lambda u: -len(skills(u)))
    for u in pool:
        room = [g for g in groups if len(g['members']) < g['capacity']]
        if strategy == 'skills':
            best = max(room, key=lambda g: (len(skills(u) - g['skills']), -len(g['members'])))
        else:
            best = min(room, key=lambda g: len(g['members']))
        best['members'].append(u)
        best['skills'] |= skills(u)
    return Response({'not_included': skipped, 'groups': [
        {'skills': sorted(g['skills']),
         'members': [{'id': u.id, 'name': u.get_full_name(), 'skills': answers[u.id].skills} for u in g['members']]}
        for g in groups]})
