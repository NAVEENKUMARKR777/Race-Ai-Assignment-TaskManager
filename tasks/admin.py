from django.contrib import admin

from tasks.models import Comment, Project, Task


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ["name", "owner", "created_at"]
    list_select_related = ["owner"]
    search_fields = ["name", "description"]
    autocomplete_fields = ["owner"]


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ["title", "project", "status", "priority", "due_date", "assigned_to"]
    list_select_related = ["project", "assigned_to"]
    list_filter = ["status", "priority"]
    search_fields = ["title"]
    autocomplete_fields = ["project", "assigned_to"]


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ["task", "author", "created_at"]
    list_select_related = ["task", "author"]
    autocomplete_fields = ["task", "author"]
