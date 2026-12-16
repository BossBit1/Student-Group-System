from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from . import models
admin.site.register(models.User, UserAdmin)
for m in (models.StudentGroup, models.Membership, models.MembershipHistory, models.Form, models.FormationResponse,
          models.PeerReview, models.Issue, models.IssueNote, models.Extension):
    admin.site.register(m)
