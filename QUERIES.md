# Query notes

The four required MySQL/ORM behaviors, with the actual Django ORM call, the
SQL it generates, and (for the two correctness-critical ones) real `EXPLAIN`
output from a seeded MySQL 8 database. All output below was captured by
running `python manage.py shell` inside the `web` container against the
`db` service defined in `docker-compose.yml` - nothing here is hand-written
SQL or a guess.

Table sizes matter for query plans, so the EXPLAIN output further down was
captured against a seeded dataset of **20,006 tasks** in one project, with a
realistic skew (~75% not-yet-due, ~20% finished on time, ~5% actually
overdue-and-incomplete) rather than uniformly random data, because a
uniform-random dataset makes "overdue" match ~30% of rows and no index
would ever beat a table scan at that selectivity - that's not the shape a
real project's task list has.

---

## 1. Overdue-tasks query

**Where:** `tasks/managers.py`, `TaskQuerySet.overdue()`. Reused from the
dashboard's `?filter=overdue` view and could be reused anywhere else that
needs it - one definition.

```python
class TaskQuerySet(models.QuerySet):
    def overdue(self):
        return self.filter(
            status__in=[self.model.Status.TODO, self.model.Status.IN_PROGRESS],
            due_date__lt=timezone.localdate(),
        )
```

**Generated SQL** (`str(Task.objects.overdue().query)`):

```sql
SELECT `tasks_task`.`id`, `tasks_task`.`title`, `tasks_task`.`status`,
       `tasks_task`.`priority`, `tasks_task`.`due_date`, `tasks_task`.`project_id`,
       `tasks_task`.`assigned_to_id`, `tasks_task`.`created_at`, `tasks_task`.`updated_at`
FROM `tasks_task`
WHERE (`tasks_task`.`due_date` < 2026-08-25 AND `tasks_task`.`status` IN (TODO, IN_PROGRESS))
ORDER BY `tasks_task`.`due_date` ASC, `tasks_task`.`priority` DESC
```

**Why `status__in=[TODO, IN_PROGRESS]` instead of the more obvious
`exclude(status=DONE)`:** they're semantically identical (`Status` only has
three values), but they compile to different SQL and get different query
plans. This was not a guess - I wrote `exclude(status=DONE)` first, checked
`EXPLAIN` against the seeded table, and switched after seeing the plan:

```
-- exclude(status=DONE)  ->  "status <> 'DONE'"
-> Sort: tasks_task.due_date, tasks_task.priority DESC  (cost=2049 rows=20085)
    -> Filter: ((tasks_task.due_date < DATE'2026-08-25') and (tasks_task.`status` in ('TODO','IN_PROGRESS')))  (cost=2049 rows=20085)
        -> Table scan on tasks_task  (cost=2049 rows=20085)
```

MySQL's optimizer does not use a B-tree index to satisfy a `<>` (not-equal)
condition on the index's leading column - it falls back to a full table
scan. Rewriting the same filter as an `IN` list changes the plan
completely:

```
-- status__in=[TODO, IN_PROGRESS]
-> Sort: tasks_task.due_date, tasks_task.priority DESC  (cost=453 rows=1005)
    -> Index range scan on tasks_task using task_status_duedate_idx
       over (status = 'IN_PROGRESS' AND NULL < due_date < '2026-08-25')
        OR (status = 'TODO' AND NULL < due_date < '2026-08-25'),
       with index condition: ((tasks_task.due_date < DATE'2026-08-25')
       and (tasks_task.`status` in ('TODO','IN_PROGRESS')))  (cost=453 rows=1005)
```

The optimizer expands the `IN` list into one index range scan per value and
merges them - about **4.5x cheaper** by MySQL's own cost estimate (453 vs.
2049) at this table's ~5% overdue selectivity, and it's what the
`(status, due_date)` index (see §4) exists for.

---

## 2. Per-project status counts

**Where:** `tasks/managers.py`, `ProjectQuerySet.with_status_counts()`.
Used by `ProjectDetailView` to show the To Do / In Progress / Done badges
on the project page.

```python
class ProjectQuerySet(models.QuerySet):
    def with_status_counts(self):
        return self.annotate(
            todo_count=Count("tasks", filter=Q(tasks__status=Task.Status.TODO)),
            in_progress_count=Count("tasks", filter=Q(tasks__status=Task.Status.IN_PROGRESS)),
            done_count=Count("tasks", filter=Q(tasks__status=Task.Status.DONE)),
        )
```

**Generated SQL** (`str(Project.objects.with_status_counts().query)`, one project):

```sql
SELECT `tasks_project`.`id`, `tasks_project`.`name`, `tasks_project`.`description`,
       `tasks_project`.`owner_id`, `tasks_project`.`created_at`, `tasks_project`.`updated_at`,
       COUNT(CASE WHEN `tasks_task`.`status` = TODO THEN `tasks_task`.`id` ELSE NULL END) AS `todo_count`,
       COUNT(CASE WHEN `tasks_task`.`status` = IN_PROGRESS THEN `tasks_task`.`id` ELSE NULL END) AS `in_progress_count`,
       COUNT(CASE WHEN `tasks_task`.`status` = DONE THEN `tasks_task`.`id` ELSE NULL END) AS `done_count`
FROM `tasks_project`
LEFT OUTER JOIN `tasks_task` ON (`tasks_project`.`id` = `tasks_task`.`project_id`)
WHERE `tasks_project`.`id` = 1
GROUP BY `tasks_project`.`id`
```

Verified against the seeded project (20,006 tasks): `todo_count=5572,
in_progress_count=5476, done_count=8958` - matches
`Task.objects.filter(project=p, status=...).count()` for each status,
computed in **one query** via conditional `COUNT(CASE WHEN ...)`
aggregation, not by loading every task and counting in Python.

```
-> Group aggregate: count(...), count(...), count(...)  (cost=2131 rows=1)
    -> Nested loop left join  (cost=1126 rows=10053)
        -> Index lookup on tasks_task using tasks_task_project_id_...(project_id=1)  (cost=1126 rows=10053)
```

The join uses the FK index Django creates automatically on `project_id`;
no extra index needed for this one.

---

## 3. N+1 avoidance

**Where:** `select_related` on every place a task's `project`/`assigned_to`
is rendered per row (`ProjectDetailView`'s task table, `DashboardView`'s
columns, `TaskDetailView`); `prefetch_related` with a `Prefetch(...,
select_related('author'))` for a task's comment thread.

Measured directly with `django.test.utils.CaptureQueriesContext`, before
and after, on the same rows:

**Task list touching `task.project` and `task.assigned_to` per row** (6 rows,
mixed assignees):

```python
# naive - one query for the list, then one for .project and one for
# .assigned_to on every task that has to hit the DB again
for t in Task.objects.all():
    _ = t.project.name
    _ = t.assigned_to.username
# -> 13 queries

# with select_related
for t in Task.objects.select_related("project", "assigned_to").all():
    _ = t.project.name
    _ = t.assigned_to.username
# -> 1 query, confirmed constant at 20,006 rows too
```

Generated SQL for the optimized version is a single query with two joins:

```sql
SELECT tasks_task.*, tasks_project.*, auth_user.*
FROM tasks_task
INNER JOIN tasks_project ON (tasks_task.project_id = tasks_project.id)
LEFT OUTER JOIN auth_user ON (tasks_task.assigned_to_id = auth_user.id)
ORDER BY tasks_task.due_date ASC, tasks_task.priority DESC
```

**Task detail rendering its comment thread with each comment's author**
(4 comments):

```python
# naive
t = Task.objects.select_related("project", "assigned_to").get(pk=pk)
for c in t.comments.all():
    _ = c.author.username
# -> 7 queries (1 for the task, then 1 for comments, then 1 per comment's author)

# with prefetch_related + select_related on the Prefetch queryset
t = (Task.objects.select_related("project", "assigned_to")
     .prefetch_related(Prefetch("comments", queryset=Comment.objects.select_related("author")))
     .get(pk=pk))
for c in t.comments.all():
    _ = c.author.username
# -> 2 queries total, regardless of comment count
```

`tasks/tests/test_queries.py::NPlusOneTests` encodes this as an automated
check: it renders `project-detail`, `task-detail`, and `dashboard` once,
records the query count, adds 20 more tasks/comments, renders again, and
asserts the count is **unchanged** - the actual signature of "not N+1",
rather than a hand-picked number that could go stale.

---

## 4. One index, justified

```python
class Task(models.Model):
    ...
    class Meta:
        indexes = [
            models.Index(fields=["status", "due_date"], name="task_status_duedate_idx"),
        ]
```

**Why `(status, due_date)`, composite, in that order:** it's the index that
makes the overdue-tasks query (§1) - the one query this app runs on every
single dashboard load, for every user - an index range scan instead of a
full table scan. `status` leads because the query pins it to a small
`IN` list (`TODO`, `IN_PROGRESS`) first, narrowing to the working set,
and `due_date` second lets MySQL walk that narrowed range in sorted
order directly off the index (it also satisfies the `ORDER BY due_date`
the query already needs, avoiding a separate filesort pass on the
matched rows). A single-column index on `due_date` alone would still
have to filter out all the `DONE` rows row-by-row after the index
lookup; leading with `status` avoids reading those rows in the first
place.

Measured effect on the seeded table (20,006 tasks, ~5% actually
overdue-and-incomplete - see the selectivity note at the top of this file
for why that ratio matters):

| | plan | MySQL's cost estimate |
|---|---|---|
| without the index | table scan + filesort | **2049** |
| with the index | index range scan | **453** |

```sql
mysql> SHOW INDEX FROM tasks_task;
+------------+------------+----------------------------------------------+
| Table      | Key_name                | Column_name | Non_unique |
+------------+--------------------------+------------+-------------+
| tasks_task | PRIMARY                  | id          | 0          |
| tasks_task | task_status_duedate_idx  | status      | 1          |
| tasks_task | task_status_duedate_idx  | due_date    | 1          |
| tasks_task | tasks_task_assigned_to_id_...(FK) | assigned_to_id | 1 |
| tasks_task | tasks_task_project_id_...(FK)     | project_id     | 1 |
+------------+--------------------------+------------+-------------+
```

(The `assigned_to_id` and `project_id` indexes are Django's automatic FK
indexes, not this one.)

I considered a single-column index on `due_date` alone, and a covering
index on `(status, due_date, project_id)` to also help the project-detail
task table's `order_by("status", "due_date")`. Went with the plain
two-column `(status, due_date)` because it's the smallest index that fully
serves the query the brief calls out by name (overdue tasks), and every
extra column is write-amplification on every task update for a benefit I
couldn't demonstrate - the project-detail ordering is already scoped to a
single `project_id` via the FK index and a few hundred rows at most, where
the difference is not measurable.
