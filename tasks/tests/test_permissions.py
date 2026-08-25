"""
Ownership/membership enforcement at the view layer.

The brief calls this out explicitly: "a direct POST from a non-owner
must fail." These tests hit the views directly with the test client
(not just checking template context), so they exercise exactly that.
"""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from tasks.models import Comment, Project, Task


class PermissionTestCase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="pass12345")
        self.assignee = User.objects.create_user("assignee", password="pass12345")
        self.outsider = User.objects.create_user("outsider", password="pass12345")

        self.project = Project.objects.create(name="Website Revamp", owner=self.owner)
        self.task = Task.objects.create(
            title="Design homepage",
            project=self.project,
            assigned_to=self.assignee,
        )


class ProjectPermissionTests(PermissionTestCase):
    def test_owner_can_edit_project(self):
        self.client.login(username="owner", password="pass12345")
        response = self.client.post(
            reverse("tasks:project-update", args=[self.project.pk]),
            {"name": "Renamed", "description": ""},
        )
        self.assertEqual(response.status_code, 302)
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, "Renamed")

    def test_non_owner_post_edit_is_rejected(self):
        self.client.login(username="assignee", password="pass12345")
        response = self.client.post(
            reverse("tasks:project-update", args=[self.project.pk]),
            {"name": "Hijacked", "description": ""},
        )
        self.assertEqual(response.status_code, 403)
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, "Website Revamp")

    def test_non_owner_post_delete_is_rejected(self):
        self.client.login(username="outsider", password="pass12345")
        response = self.client.post(reverse("tasks:project-delete", args=[self.project.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())

    def test_owner_can_delete_project(self):
        self.client.login(username="owner", password="pass12345")
        response = self.client.post(reverse("tasks:project-delete", args=[self.project.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Project.objects.filter(pk=self.project.pk).exists())

    def test_member_can_view_project(self):
        self.client.login(username="assignee", password="pass12345")
        response = self.client.get(reverse("tasks:project-detail", args=[self.project.pk]))
        self.assertEqual(response.status_code, 200)

    def test_non_member_cannot_view_project(self):
        self.client.login(username="outsider", password="pass12345")
        response = self.client.get(reverse("tasks:project-detail", args=[self.project.pk]))
        self.assertEqual(response.status_code, 403)

    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get(reverse("tasks:project-detail", args=[self.project.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)


class TaskPermissionTests(PermissionTestCase):
    def test_owner_can_create_task(self):
        self.client.login(username="owner", password="pass12345")
        response = self.client.post(
            reverse("tasks:task-create", args=[self.project.pk]),
            {"title": "Write copy", "status": "TODO", "priority": "MEDIUM", "due_date": "", "assigned_to": ""},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Task.objects.filter(title="Write copy").exists())

    def test_assignee_cannot_create_task(self):
        """Task creation is owner-only by design (see README assumptions)."""
        self.client.login(username="assignee", password="pass12345")
        response = self.client.post(
            reverse("tasks:task-create", args=[self.project.pk]),
            {"title": "Sneaky task", "status": "TODO", "priority": "MEDIUM", "due_date": "", "assigned_to": ""},
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Task.objects.filter(title="Sneaky task").exists())

    def test_non_owner_post_edit_task_is_rejected(self):
        self.client.login(username="assignee", password="pass12345")
        response = self.client.post(
            reverse("tasks:task-update", args=[self.task.pk]),
            {"title": "Hijacked", "status": "TODO", "priority": "MEDIUM", "due_date": "", "assigned_to": ""},
        )
        self.assertEqual(response.status_code, 403)
        self.task.refresh_from_db()
        self.assertEqual(self.task.title, "Design homepage")

    def test_owner_can_edit_task(self):
        self.client.login(username="owner", password="pass12345")
        response = self.client.post(
            reverse("tasks:task-update", args=[self.task.pk]),
            {"title": "Design homepage v2", "status": "IN_PROGRESS", "priority": "HIGH", "due_date": "", "assigned_to": ""},
        )
        self.assertEqual(response.status_code, 302)
        self.task.refresh_from_db()
        self.assertEqual(self.task.title, "Design homepage v2")

    def test_non_owner_post_delete_task_is_rejected(self):
        self.client.login(username="assignee", password="pass12345")
        response = self.client.post(reverse("tasks:task-delete", args=[self.task.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Task.objects.filter(pk=self.task.pk).exists())

    def test_assignee_can_view_task(self):
        self.client.login(username="assignee", password="pass12345")
        response = self.client.get(reverse("tasks:task-detail", args=[self.task.pk]))
        self.assertEqual(response.status_code, 200)

    def test_outsider_cannot_view_task(self):
        self.client.login(username="outsider", password="pass12345")
        response = self.client.get(reverse("tasks:task-detail", args=[self.task.pk]))
        self.assertEqual(response.status_code, 403)


class CommentPermissionTests(PermissionTestCase):
    def test_member_can_comment(self):
        self.client.login(username="assignee", password="pass12345")
        response = self.client.post(
            reverse("tasks:comment-create", args=[self.task.pk]),
            {"body": "Looks good so far."},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Comment.objects.filter(task=self.task, author=self.assignee).exists())

    def test_owner_can_comment(self):
        self.client.login(username="owner", password="pass12345")
        response = self.client.post(
            reverse("tasks:comment-create", args=[self.task.pk]),
            {"body": "Ship it."},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Comment.objects.filter(task=self.task, author=self.owner).exists())

    def test_non_member_cannot_comment(self):
        self.client.login(username="outsider", password="pass12345")
        response = self.client.post(
            reverse("tasks:comment-create", args=[self.task.pk]),
            {"body": "I shouldn't be able to post this."},
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Comment.objects.filter(task=self.task, author=self.outsider).exists())
