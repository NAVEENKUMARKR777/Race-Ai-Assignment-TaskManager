"""
Custom querysets for the two MySQL/ORM requirements that read most
naturally as manager/queryset methods: the overdue-tasks filter and
the per-project status counts. Kept here (rather than inline in
views) so there is exactly one reusable place that defines each query.
"""

from django.db import models
from django.db.models import Count, Q
from django.utils import timezone


class TaskQuerySet(models.QuerySet):
    def overdue(self):
        """
        Tasks whose due_date has passed and that are not yet Done.

        Deliberately status__in=[TODO, IN_PROGRESS] rather than
        exclude(status=DONE): both are semantically equivalent (Status
        only has 3 values), but MySQL's optimizer will use the
        (status, due_date) index for an IN-list (it expands to an
        index range scan per value) while it falls back to a full
        table scan for status <> 'DONE'. Confirmed via EXPLAIN - see
        QUERIES.md.
        """
        return self.filter(
            status__in=[self.model.Status.TODO, self.model.Status.IN_PROGRESS],
            due_date__lt=timezone.localdate(),
        )

    def for_user(self, user):
        return self.filter(assigned_to=user)

    def with_related(self):
        """select_related the forward FKs this app renders together most often."""
        return self.select_related("project", "assigned_to")


class ProjectQuerySet(models.QuerySet):
    def with_status_counts(self):
        """
        Annotate each project with the count of its tasks in each status,
        in a single query via conditional aggregation (Count + filter),
        instead of fetching every task and counting in Python.
        """
        from tasks.models import Task

        return self.annotate(
            todo_count=Count("tasks", filter=Q(tasks__status=Task.Status.TODO)),
            in_progress_count=Count("tasks", filter=Q(tasks__status=Task.Status.IN_PROGRESS)),
            done_count=Count("tasks", filter=Q(tasks__status=Task.Status.DONE)),
        )

    def visible_to(self, user):
        """Projects the user is a member of: owner, or assigned a task in it."""
        return self.filter(Q(owner=user) | Q(tasks__assigned_to=user)).distinct()
