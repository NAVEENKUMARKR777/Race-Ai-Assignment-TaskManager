"""
Access-control mixins for the tasks app.

These enforce ownership/membership at the view layer (test_func runs
in dispatch(), before the handler runs), so a direct POST from a
non-owner/non-member gets a 403 regardless of what the template
would have rendered.
"""

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404

from tasks.models import Project, Task


class _OwnershipCheckMixin(LoginRequiredMixin, UserPassesTestMixin):
    """
    Shared handle_no_permission() override.

    LoginRequiredMixin and UserPassesTestMixin both read the same
    `raise_exception` flag from AccessMixin, so setting it to always
    raise 403 would also 403 an anonymous visitor instead of sending
    them to the login page. Overriding here keeps the two cases
    distinct: anonymous -> redirect to login, authenticated-but-not-
    authorized -> 403.
    """

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            raise PermissionDenied(self.get_permission_denied_message())
        return super().handle_no_permission()


class ProjectOwnerRequiredMixin(_OwnershipCheckMixin):
    """Only the project's owner may proceed. URL kwarg: pk = project id."""

    def get_project(self):
        return get_object_or_404(Project, pk=self.kwargs["pk"])

    def test_func(self):
        return self.get_project().is_owner(self.request.user)


class ProjectMemberRequiredMixin(_OwnershipCheckMixin):
    """Owner or anyone assigned a task in the project. URL kwarg: pk = project id."""

    def get_project(self):
        return get_object_or_404(Project, pk=self.kwargs["pk"])

    def test_func(self):
        return self.get_project().is_member(self.request.user)


class ProjectOwnerForCreateMixin(_OwnershipCheckMixin):
    """Only the project's owner may create tasks in it. URL kwarg: project_pk."""

    def get_project(self):
        return get_object_or_404(Project, pk=self.kwargs["project_pk"])

    def test_func(self):
        return self.get_project().is_owner(self.request.user)


class TaskOwnerRequiredMixin(_OwnershipCheckMixin):
    """Only the parent project's owner may edit/delete the task. URL kwarg: pk = task id."""

    def get_task(self):
        return get_object_or_404(Task.objects.select_related("project"), pk=self.kwargs["pk"])

    def test_func(self):
        return self.get_task().project.is_owner(self.request.user)


class TaskMemberRequiredMixin(_OwnershipCheckMixin):
    """Anyone who can view the task's project may view/comment on the task."""

    def get_task(self):
        return get_object_or_404(Task.objects.select_related("project"), pk=self.kwargs["pk"])

    def test_func(self):
        return self.get_task().project.is_member(self.request.user)
