"""
Access-control mixins for the tasks app.

These enforce ownership/membership at the view layer (test_func runs
in dispatch(), before the handler runs), so a direct POST from a
non-owner/non-member gets a 403 regardless of what the template
would have rendered.
"""

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.shortcuts import get_object_or_404

from tasks.models import Project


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
