from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404
from django.urls import reverse_lazy
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from tasks.forms import ProjectForm
from tasks.models import Project
from tasks.permissions import ProjectMemberRequiredMixin, ProjectOwnerRequiredMixin


class ProjectListView(LoginRequiredMixin, ListView):
    """Projects the current user is a member of (owner, or assigned a task in it)."""

    template_name = "tasks/project_list.html"
    context_object_name = "projects"

    def get_queryset(self):
        return Project.objects.visible_to(self.request.user).select_related("owner")


class ProjectDetailView(ProjectMemberRequiredMixin, DetailView):
    template_name = "tasks/project_detail.html"
    context_object_name = "project"

    def get_object(self):
        return get_object_or_404(Project.objects.select_related("owner"), pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["is_owner"] = self.object.is_owner(self.request.user)
        return context


class ProjectCreateView(LoginRequiredMixin, CreateView):
    model = Project
    form_class = ProjectForm
    template_name = "tasks/project_form.html"

    def form_valid(self, form):
        form.instance.owner = self.request.user
        return super().form_valid(form)


class ProjectUpdateView(ProjectOwnerRequiredMixin, UpdateView):
    model = Project
    form_class = ProjectForm
    template_name = "tasks/project_form.html"

    def get_object(self, queryset=None):
        return self.get_project()


class ProjectDeleteView(ProjectOwnerRequiredMixin, DeleteView):
    model = Project
    template_name = "tasks/project_confirm_delete.html"
    success_url = reverse_lazy("tasks:project-list")

    def get_object(self, queryset=None):
        return self.get_project()
