from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Login is by email (stored as username). Role decides what the user may access."""
    role = models.CharField(max_length=10, choices=[('staff', 'Staff'), ('student', 'Student')], default='student')
    student_id = models.CharField(max_length=20, blank=True)


class StudentGroup(models.Model):
    name = models.CharField(max_length=60)
    semester = models.CharField(max_length=30)
    def __str__(self): return self.name


class Membership(models.Model):
    group = models.ForeignKey(StudentGroup, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    role_text = models.CharField(max_length=120, blank=True)
    active = models.BooleanField(default=True)


class MembershipHistory(models.Model):
    """Every membership change creates a new dated old/new record with a required reason."""
    group = models.ForeignKey(StudentGroup, on_delete=models.CASCADE)
    changed_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    old_members = models.TextField()
    new_members = models.TextField()
    reason = models.TextField()
    changed_at = models.DateTimeField(auto_now_add=True)


class Form(models.Model):
    kind = models.CharField(max_length=12, choices=[('formation', 'Formation'), ('peer_review', 'Peer review')])
    title = models.CharField(max_length=120)
    deadline = models.DateTimeField()
    config = models.JSONField(default=dict, blank=True)  # staff-edited prompts and options
    def __str__(self): return self.title


class FormationResponse(models.Model):
    form = models.ForeignKey(Form, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    skills = models.TextField(blank=True)
    availability = models.CharField(max_length=40, blank=True)
    comment = models.TextField(blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    class Meta: unique_together = ('form', 'user')


class PeerReview(models.Model):
    form = models.ForeignKey(Form, on_delete=models.CASCADE)
    reviewer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='reviews_written')
    reviewee = models.ForeignKey(User, on_delete=models.CASCADE, related_name='reviews_received')
    q1 = models.PositiveSmallIntegerField(null=True)
    q2 = models.PositiveSmallIntegerField(null=True)
    comment = models.TextField(blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    class Meta: unique_together = ('form', 'reviewer', 'reviewee')


class Issue(models.Model):
    group = models.ForeignKey(StudentGroup, on_delete=models.CASCADE)
    student = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='issues_about')
    category = models.CharField(max_length=30, choices=[('unequal participation', 'Unequal participation'), ('conflict', 'Conflict')])
    description = models.TextField()
    status = models.CharField(max_length=12, choices=[('Open', 'Open'), ('In progress', 'In progress'), ('Resolved', 'Resolved')], default='Open')
    owner = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='issues_owned')
    follow_up = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class IssueNote(models.Model):
    issue = models.ForeignKey(Issue, on_delete=models.CASCADE)
    author = models.ForeignKey(User, on_delete=models.CASCADE)
    note = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class Extension(models.Model):
    """A staff-approved deadline extension for one student on one form."""
    form = models.ForeignKey(Form, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='extensions')
    until = models.DateTimeField()
    reason = models.TextField()
    extended_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='extensions_granted')
    created_at = models.DateTimeField(auto_now_add=True)
