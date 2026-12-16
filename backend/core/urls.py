from django.urls import path
from . import views
urlpatterns = [
    path('auth/login/', views.login), path('auth/signup/', views.signup),
    path('staff/overview/', views.staff_overview), path('student/home/', views.student_home),
    path('staff/groups/', views.staff_groups), path('staff/groups/create/', views.create_group),
    path('staff/groups/export/', views.export_group_roster),
    path('staff/groups/create-suggested/', views.create_suggested_groups),
    path('staff/students/import/', views.import_students),
    path('staff/groups/<int:group_id>/change/', views.change_membership),
    path('student/forms/', views.student_forms), path('student/formation/', views.submit_formation),
    path('student/peer-review/', views.submit_review), path('staff/reviews/', views.staff_reviews),
    path('staff/issues/', views.staff_issues), path('staff/issues/create/', views.create_issue),
    path('staff/issues/<int:issue_id>/update/', views.update_issue), path('staff/flags/', views.staff_flags),
    path('staff/stats/', views.staff_stats), path('staff/groups/suggest/', views.suggest_groups), path('staff/formation/', views.staff_formation),
    path('staff/forms/', views.staff_forms), path('staff/forms/<int:form_id>/update/', views.update_form),
    path('staff/deadlines/', views.staff_deadlines), path('staff/deadlines/extend/', views.extend_deadline),
]
