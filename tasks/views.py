from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DeleteView, DetailView, ListView, TemplateView, UpdateView

from tasks.forms import CommentForm, ProjectForm, TaskForm
from tasks.models import Comment, Project, Task
from tasks.permissions import (
    ProjectMemberRequiredMixin,
    ProjectOwnerForCreateMixin,
    ProjectOwnerRequiredMixin,
    TaskMemberRequiredMixin,
    TaskOwnerRequiredMixin,
)


class DashboardView(LoginRequiredMixin, TemplateView):
    """Logged-in landing page: the current user's assigned tasks, grouped by status."""

    template_name = "tasks/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user

        my_tasks = Task.objects.for_user(user).select_related("project")
        show_overdue = self.request.GET.get("filter") == "overdue"
        if show_overdue:
            my_tasks = my_tasks.overdue()

        context.update(
            {
                "show_overdue": show_overdue,
                "overdue_count": Task.objects.for_user(user).overdue().count(),
                "todo_tasks": my_tasks.filter(status=Task.Status.TODO),
                "in_progress_tasks": my_tasks.filter(status=Task.Status.IN_PROGRESS),
                "done_tasks": my_tasks.filter(status=Task.Status.DONE),
                "today": timezone.localdate(),
            }
        )
        return context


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
        # with_status_counts() annotates todo/in_progress/done counts in one
        # query (conditional Count), instead of fetching every task and
        # counting in Python. See QUERIES.md.
        return get_object_or_404(
            Project.objects.with_status_counts().select_related("owner"),
            pk=self.kwargs["pk"],
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["is_owner"] = self.object.is_owner(self.request.user)
        context["tasks"] = self.object.tasks.select_related("assigned_to").order_by("status", "due_date")
        context["today"] = timezone.localdate()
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


class TaskDetailView(TaskMemberRequiredMixin, DetailView):
    template_name = "tasks/task_detail.html"
    context_object_name = "task"

    def get_object(self):
        return get_object_or_404(
            Task.objects.select_related("project", "assigned_to").prefetch_related(
                Prefetch("comments", queryset=Comment.objects.select_related("author"))
            ),
            pk=self.kwargs["pk"],
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["can_manage"] = self.object.project.is_owner(self.request.user)
        context["comment_form"] = CommentForm()
        return context


class TaskCreateView(ProjectOwnerForCreateMixin, CreateView):
    """A task can be assigned to any user via assigned_to, not just the owner."""

    model = Task
    form_class = TaskForm
    template_name = "tasks/task_form.html"

    def form_valid(self, form):
        form.instance.project = self.get_project()
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["project"] = self.get_project()
        return context


class TaskUpdateView(TaskOwnerRequiredMixin, UpdateView):
    model = Task
    form_class = TaskForm
    template_name = "tasks/task_form.html"

    def get_object(self, queryset=None):
        return self.get_task()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["project"] = self.object.project
        return context


class TaskDeleteView(TaskOwnerRequiredMixin, DeleteView):
    model = Task
    template_name = "tasks/task_confirm_delete.html"

    def get_object(self, queryset=None):
        return self.get_task()

    def get_success_url(self):
        return reverse("tasks:project-detail", args=[self.object.project_id])


class CommentCreateView(LoginRequiredMixin, View):
    """Any user who can view the task (a project member) may comment on it."""

    def get_task(self):
        return get_object_or_404(Task.objects.select_related("project"), pk=self.kwargs["pk"])

    def post(self, request, pk):
        task = self.get_task()
        if not task.project.is_member(request.user):
            raise PermissionDenied("You must be a project member to comment on this task.")

        form = CommentForm(request.POST)
        if form.is_valid():
            comment = form.save(commit=False)
            comment.task = task
            comment.author = request.user
            comment.save()
            return redirect(task.get_absolute_url())

        context = {
            "task": Task.objects.select_related("project", "assigned_to")
            .prefetch_related(Prefetch("comments", queryset=Comment.objects.select_related("author")))
            .get(pk=task.pk),
            "comment_form": form,
            "can_manage": task.project.is_owner(request.user),
        }
        return render(request, "tasks/task_detail.html", context)
