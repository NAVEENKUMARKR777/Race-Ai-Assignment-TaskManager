# Task Manager

A small multi-user task manager: users create projects, add tasks, assign
them to teammates, and comment on them, with a dashboard of "my tasks."
Built with Django + MySQL as a take-home assignment; see
[QUERIES.md](QUERIES.md) for the ORM/query write-up.

## Stack

- Python 3.12, Django 5.2 (LTS)
- MySQL 8.0 via `mysqlclient`
- Docker Compose for local setup (app + database)

## Quickstart (Docker Compose)

Requires Docker Desktop (or Docker Engine + Compose plugin).

```bash
cp .env.example .env
docker compose build
docker compose up -d db
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py createsuperuser --noinput   # uses DJANGO_SUPERUSER_* from .env
docker compose up web
```

Then visit **http://localhost:8000/**. Log in with the superuser created
above (`admin` / `admin12345` by default - change these in `.env` before
running the command if you want different credentials), or register a new
account at `/accounts/register/`.

To stop everything: `docker compose down` (add `-v` to also drop the MySQL
data volume and start fresh next time).

### Running the test suite

```bash
docker compose run --rm web python manage.py test
```

This runs against a real MySQL `test_taskmanager` database that Django
creates and drops automatically. The `mysql-init/10-grant-test-privileges.sh`
script (mounted into the `db` container, runs once on first init) grants the
app user privileges to create it - a **local-dev-only** convenience, not
something to reuse in production.

## Running without Docker (optional)

If you'd rather run Django on the host against a MySQL instance (Docker or
otherwise) exposed on `localhost:3306`:

```bash
python -m venv .venv
source .venv/bin/activate            # .venv\Scripts\activate on Windows
pip install -r requirements.txt
cp .env.example .env                 # then edit DB_HOST=127.0.0.1
docker compose up -d db              # or point at your own MySQL
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

`mysqlclient` needs MySQL's client dev headers to build (`libmysqlclient-dev`
on Debian/Ubuntu, `mysql-connector-c` via Homebrew on macOS, or the MySQL
Connector/C + Visual C++ Build Tools on Windows) - this is the main reason
Docker is the recommended path.

## Environment variables

See [.env.example](.env.example) for the full list with comments. Copy it
to `.env` before running anything; both Docker Compose and a host-run
Django read from it (`python-dotenv` loads `.env` in `settings.py`, and
`docker-compose.yml` also passes it via `env_file`).

## What's implemented

- **Auth**: register / log in / log out via Django's built-in
  `django.contrib.auth` (`UserCreationForm`, `LoginView`, `LogoutView`).
- **Projects**: full CRUD. Only the owner can edit/delete a project
  (enforced in `tasks/permissions.py`'s `ProjectOwnerRequiredMixin`, which
  returns **403** on a direct POST from a non-owner - not just a hidden
  button). Any member (owner, or anyone assigned a task in the project)
  can view it.
- **Tasks**: full CRUD, scoped to a project, with `status`
  (To Do / In Progress / Done) and `priority` (Low / Medium / High) as
  Django `choices`. `assigned_to` accepts any user, not just the owner.
  Same ownership enforcement pattern as projects.
- **Comments**: append-only; any project member who can view a task can
  comment on it.
- **Dashboard**: the logged-in landing page (`/`), showing the current
  user's assigned tasks in To Do / In Progress / Done columns, plus an
  `?filter=overdue` toggle.
- **The four MySQL/ORM requirements** (overdue-tasks query, per-project
  status counts, N+1 avoidance, one justified index): see
  [QUERIES.md](QUERIES.md) for the ORM calls, generated SQL, `EXPLAIN`
  output, and reasoning.
- **Tests** (`tasks/tests/`): view-layer permission enforcement
  (non-owner/non-member POSTs and GETs get 403; anonymous users get
  redirected to log in) and query correctness/efficiency (overdue and
  status-count results are correct and single-query; page renders don't
  scale their query count with row count). Run with
  `docker compose run --rm web python manage.py test`.
- **Admin**: all three models are registered (`tasks/admin.py`) with
  `list_select_related` for the list pages, for anything not worth a
  custom view.

## Assumptions

The brief says to make a reasonable call on anything ambiguous and note it
here rather than stall, so:

- **Task creation is owner-only.** The brief states only that *edit/delete*
  is owner-restricted, and separately says "any project member can view the
  project and its tasks" - it doesn't explicitly say who may *create* a
  task. Given the brief's own framing ("a user creates projects, adds tasks
  to them, assigns tasks to teammates"), I read task creation as part of
  the owner's project-management role, alongside edit/delete, and
  restricted it the same way (`ProjectOwnerForCreateMixin`). Assignment
  itself is unrestricted per the brief - `assigned_to` accepts any user.
- **Project list scope.** `/projects/` shows only projects the current user
  is a member of (owner, or assigned a task in it), not every project in
  the system - consistent with "any project member... can view the project
  and its tasks" implying non-members shouldn't see it show up at all,
  not just be blocked from opening it.
- **Membership definition.** Used the brief's own suggested definition
  literally: owner, or currently assigned at least one task in the
  project (`Project.is_member()`). A user unassigned from every task in a
  project loses membership (and thus view access) - there's no separate
  persisted "team" concept, by design, since the brief doesn't ask for one.
- **Dashboard "my tasks" scope.** Only tasks where the user is
  `assigned_to`, per the brief's definition, not tasks in projects they
  own but aren't assigned on.
