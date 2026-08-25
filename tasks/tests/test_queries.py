"""
Correctness + efficiency of the four required MySQL/ORM behaviors:
overdue tasks, per-project status counts, N+1 avoidance, and (implicitly)
that the composite index migration applied. See QUERIES.md for the
generated SQL and reasoning behind each.
"""

import datetime

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from tasks.models import Project, Task


class OverdueQueryTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="pass12345")
        self.project = Project.objects.create(name="Launch", owner=self.owner)
        today = timezone.localdate()

        self.overdue_todo = Task.objects.create(
            title="Overdue todo", project=self.project,
            due_date=today - datetime.timedelta(days=3), status=Task.Status.TODO,
        )
        self.overdue_in_progress = Task.objects.create(
            title="Overdue in progress", project=self.project,
            due_date=today - datetime.timedelta(days=1), status=Task.Status.IN_PROGRESS,
        )
        self.overdue_but_done = Task.objects.create(
            title="Late but finished", project=self.project,
            due_date=today - datetime.timedelta(days=1), status=Task.Status.DONE,
        )
        self.due_today = Task.objects.create(
            title="Due today", project=self.project, due_date=today, status=Task.Status.TODO,
        )
        self.due_in_future = Task.objects.create(
            title="Due later", project=self.project,
            due_date=today + datetime.timedelta(days=5), status=Task.Status.TODO,
        )
        self.no_due_date = Task.objects.create(title="No due date", project=self.project)

    def test_overdue_excludes_done_and_not_yet_due(self):
        overdue_ids = set(Task.objects.overdue().values_list("id", flat=True))
        self.assertEqual(
            overdue_ids,
            {self.overdue_todo.id, self.overdue_in_progress.id},
        )

    def test_overdue_is_a_single_query(self):
        with self.assertNumQueries(1):
            list(Task.objects.overdue())


class ProjectStatusCountTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="pass12345")
        self.project = Project.objects.create(name="Launch", owner=self.owner)
        Task.objects.create(title="t1", project=self.project, status=Task.Status.TODO)
        Task.objects.create(title="t2", project=self.project, status=Task.Status.TODO)
        Task.objects.create(title="t3", project=self.project, status=Task.Status.IN_PROGRESS)
        Task.objects.create(title="t4", project=self.project, status=Task.Status.DONE)
        Task.objects.create(title="t5", project=self.project, status=Task.Status.DONE)
        Task.objects.create(title="t6", project=self.project, status=Task.Status.DONE)

    def test_counts_are_correct(self):
        project = Project.objects.with_status_counts().get(pk=self.project.pk)
        self.assertEqual(project.todo_count, 2)
        self.assertEqual(project.in_progress_count, 1)
        self.assertEqual(project.done_count, 3)

    def test_counts_computed_in_a_single_query(self):
        with self.assertNumQueries(1):
            project = Project.objects.with_status_counts().get(pk=self.project.pk)
            # Access the annotated attributes; they must already be
            # populated by the query above, not computed in Python.
            project.todo_count, project.in_progress_count, project.done_count


class NPlusOneTests(TestCase):
    """
    Renders the pages that touch a related object per row (project
    detail's task table, task detail's comment thread, the dashboard)
    and proves the query count does NOT grow when the row count does -
    the actual signature of an N+1.
    """

    def setUp(self):
        self.owner = User.objects.create_user("owner", password="pass12345")
        self.assignee = User.objects.create_user("assignee", password="pass12345")
        self.project = Project.objects.create(name="Launch", owner=self.owner)
        self.tasks = [
            Task.objects.create(title=f"Task {i}", project=self.project, assigned_to=self.assignee)
            for i in range(3)
        ]
        for task in self.tasks:
            task.comments.create(author=self.owner, body="Looks good")
            task.comments.create(author=self.assignee, body="Thanks")

    def test_project_detail_query_count_is_independent_of_task_count(self):
        self.client.login(username="owner", password="pass12345")
        url = reverse("tasks:project-detail", args=[self.project.pk])

        with CaptureQueriesContext(connection) as ctx:
            self.client.get(url)
        baseline = len(ctx.captured_queries)

        for i in range(20):
            Task.objects.create(title=f"Extra {i}", project=self.project, assigned_to=self.assignee)

        with CaptureQueriesContext(connection) as ctx:
            self.client.get(url)
        self.assertEqual(len(ctx.captured_queries), baseline)

    def test_task_detail_query_count_is_independent_of_comment_count(self):
        self.client.login(username="owner", password="pass12345")
        task = self.tasks[0]
        url = reverse("tasks:task-detail", args=[task.pk])

        with CaptureQueriesContext(connection) as ctx:
            self.client.get(url)
        baseline = len(ctx.captured_queries)

        for i in range(20):
            task.comments.create(author=self.assignee, body=f"Comment {i}")

        with CaptureQueriesContext(connection) as ctx:
            self.client.get(url)
        self.assertEqual(len(ctx.captured_queries), baseline)

    def test_dashboard_query_count_is_independent_of_task_count(self):
        self.client.login(username="assignee", password="pass12345")
        url = reverse("tasks:dashboard")

        with CaptureQueriesContext(connection) as ctx:
            self.client.get(url)
        baseline = len(ctx.captured_queries)

        for i in range(20):
            Task.objects.create(title=f"More {i}", project=self.project, assigned_to=self.assignee)

        with CaptureQueriesContext(connection) as ctx:
            self.client.get(url)
        self.assertEqual(len(ctx.captured_queries), baseline)
