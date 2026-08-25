"""
Access-control mixins for the tasks app.

These enforce ownership/membership at the view layer (test_func runs
in dispatch(), before the handler runs), so a direct POST from a
non-owner/non-member gets a 403 regardless of what the template
would have rendered.
"""

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.shortcuts import get_object_or_404

from tasks.models import Project, Task


class ProjectOwnerRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Only the project's owner may proceed. URL kwarg: pk = project id."""

    raise_exception = True

    def get_project(self):
        return get_object_or_404(Project, pk=self.kwargs["pk"])

    def test_func(self):
        return self.get_project().is_owner(self.request.user)


class ProjectMemberRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Owner or anyone assigned a task in the project. URL kwarg: pk = project id."""

    raise_exception = True

    def get_project(self):
        return get_object_or_404(Project, pk=self.kwargs["pk"])

    def test_func(self):
        return self.get_project().is_member(self.request.user)


class ProjectOwnerForCreateMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Only the project's owner may create tasks in it. URL kwarg: project_pk."""

    raise_exception = True

    def get_project(self):
        return get_object_or_404(Project, pk=self.kwargs["project_pk"])

    def test_func(self):
        return self.get_project().is_owner(self.request.user)


class TaskOwnerRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Only the parent project's owner may edit/delete the task. URL kwarg: pk = task id."""

    raise_exception = True

    def get_task(self):
        return get_object_or_404(Task.objects.select_related("project"), pk=self.kwargs["pk"])

    def test_func(self):
        return self.get_task().project.is_owner(self.request.user)


class TaskMemberRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Anyone who can view the task's project may view/comment on the task."""

    raise_exception = True

    def get_task(self):
        return get_object_or_404(Task.objects.select_related("project"), pk=self.kwargs["pk"])

    def test_func(self):
        return self.get_task().project.is_member(self.request.user)
