---
site: C
task_id: backend-contract-and-prerequisites
step: 6
status: completed
next_task: backend-tasks-crud-galera
artifact_path: SITE_C_BackendContractAgreed.md
pushed: true
---

# Site C — backend contract agreed for HTML-only To-Do app

## Mental model & goal

The next application milestone is a **server-rendered, HTML-only To-Do backend** backed
by Galera. The static worker previews remain useful as access tests, but the real app
will store tasks in the existing application database and later run as a shared Swarm
service behind Traefik.

This handoff records the team-agreed contract. It does **not** claim the backend is
implemented or deployed. Uploads are part of the overall stack, but the first backend
milestone is deliberately DB-only so failures are easier to isolate.

## Context & current state

User-provided live database name:

```text
app
```

User-provided tables:

```text
audit_log
categories
files
note_tags
notes
tags
users
```

User-provided columns:

| Table | Columns |
|---|---|
| `audit_log` | `id, user_id, action, details, created_at` |
| `categories` | `id, user_id, name` |
| `files` | `id, note_id, user_id, filename, object_key, content_type, size_bytes, created_at` |
| `note_tags` | `note_id, tag_id` |
| `notes` | `id, user_id, category_id, title, content, is_pinned, created_at, updated_at` |
| `tags` | `id, name` |
| `users` | `id, username, password_hash, role, created_at` |

User-provided foreign keys:

| Table | Column | References |
|---|---|---|
| `categories` | `user_id` | `users.id` |
| `note_tags` | `note_id` | `notes.id` |
| `note_tags` | `tag_id` | `tags.id` |
| `notes` | `user_id` | `users.id` |
| `notes` | `category_id` | `categories.id` |
| `files` | `note_id` | `notes.id` |
| `files` | `user_id` | `users.id` |

Agreed stack:

```text
Python + Flask + Gunicorn
Server-rendered Jinja2 HTML
PyMySQL for Galera
boto3 for Garage
No JavaScript
No CSS
```

Agreed first-backend routes:

```text
GET  /                    -> list tasks
POST /tasks               -> create task
POST /tasks/<id>/done     -> mark complete/incomplete
POST /tasks/<id>/delete   -> delete task
```

Agreed identity model:

```text
Pre-created user selection: choose alice/bob from a form.
This is explicitly not real security.
```

Agreed milestone ordering:

```text
First backend milestone: tasks stored in Galera: list, add, complete, delete.
Uploads: deferred to a separate addition after DB-backed tasks work.
```

## Key decisions

1. **Application database is `app`, not `notes_app`.**  
   `notes_app` was an earlier test database. Backend configuration and grants must target
   `app`.

2. **Tasks map to `app.notes`.**  
   The first backend will treat notes as tasks:
   - `title` = task title
   - `content` = optional task description/details
   - `user_id` = selected pre-created user
   - `category_id` = optional/default category only if schema allows it
   - `is_pinned` remains existing behavior, not completion state

3. **Completion state: verified live as `app.notes.done`.**
   The agreed route `POST /tasks/<id>/done` requires a persisted complete/incomplete
   state. The user added and verified the column on manager-c. The live column name is
   **`done`**, not the earlier proposed `is_done`:

   ```text
   done tinyint(1) NOT NULL DEFAULT 0
   ```

   Recorded migration: `infra/backend/migrations/001_add_notes_done.sql`. It is already
   applied; do not re-run DDL casually on multiple Galera nodes.

4. **User selection is not authentication.**  
   The backend may set a signed session cookie containing the selected username/user ID.
   It must not claim password security. The existing `users.password_hash` column is
   ignored for this milestone.

5. **Ownership checks are still required.**  
   Even without real auth, task update/delete must be scoped to the selected user:

   ```sql
   WHERE id = %s AND user_id = %s
   ```

   Never trust a task ID alone.

6. **No hardcoded Galera IDs.**  
   Galera auto-increment offsets differ by node. Use database-generated IDs and look up
   users by username.

7. **Uploads are deferred.**  
   `boto3` and Garage remain in the agreed stack, and `app.files` exists for later, but
   the first implementation should not include upload routes. This isolates Flask,
   Galera, credentials, and SQL behavior before adding S3 behavior.

8. **Secrets stay out of Git.**  
   DB password, Flask session secret, and later S3 keys must be injected privately at
   runtime. No real values in stack files, templates, image history, or chat.

## Prerequisites still to verify before live backend integration

### P1. Confirm exact table definitions and defaults

Run on **manager-c**:

```bash
sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' -e "SHOW CREATE TABLE app.notes\G"
sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' -e "SHOW CREATE TABLE app.users\G"
sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' -e "SHOW CREATE TABLE app.categories\G"
```

Needed facts:

- Is `notes.category_id` nullable?
- Does `notes.updated_at` auto-update?
- Are `title`/`content` nullable or defaulted?
- Do `alice` and `bob` already exist in `app.users`?

Check pre-created users:

```bash
sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SELECT id, username, role FROM app.users WHERE username IN ('alice','bob');"
```

Expected: one row each for `alice` and `bob`. If missing, create them through the agreed
seed process before backend testing. Do not assume their IDs.

### P2. Verify Galera health

Run on **manager-c**:

```bash
sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SHOW STATUS WHERE Variable_name IN ('wsrep_cluster_size','wsrep_cluster_status','wsrep_local_state_comment','wsrep_ready');"
```

Expected:

```text
wsrep_cluster_size = 3
wsrep_cluster_status = Primary
wsrep_local_state_comment = Synced
wsrep_ready = ON
```

### P3. Limited app account for `app` — grants verified, TCP check pending

User output on 2026-12-04 verified `GRANT SELECT, INSERT, UPDATE, DELETE ON app.* TO
'appuser'@'172.16.%'`. The earlier runbook used `notes_app`; the real backend needs `app`.
Do not store the password hash shown by `SHOW GRANTS` in Git.

Check existing grants:

```bash
sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SHOW GRANTS FOR 'appuser'@'172.16.%';"
```

If the account does not exist or lacks `app` access, run once on one manager:

```bash
sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' -e "CREATE USER IF NOT EXISTS 'appuser'@'172.16.%' IDENTIFIED BY 'CHANGE_ME_APP'; GRANT SELECT, INSERT, UPDATE, DELETE ON app.* TO 'appuser'@'172.16.%';"
```

Then verify over TCP from the manager LAN IP:

```bash
sudo docker exec galera mariadb -uappuser -p'CHANGE_ME_APP' -h 172.16.3.11 --protocol=TCP \
  -e "SELECT COUNT(*) FROM app.notes; SHOW DATABASES;"
```

Expected: the count works and the account does not gain access to unrelated databases.
Replace placeholder passwords privately before audit; do not commit them.

### P4. Completion-column migration — applied as `done`

The user applied the completion column and verified it with `DESCRIBE app.notes`.
The live column is `done tinyint(1) NOT NULL DEFAULT 0`. The recorded migration is
`infra/backend/migrations/001_add_notes_done.sql`.

Verification command if needed:

```bash
sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='app' AND TABLE_NAME='notes' AND COLUMN_NAME='done';"
```

Expected: `done`, `tinyint(1)`, `NO`, default `0`.

### P5. Garage evidence remains required before uploads, not before DB-only tasks

User reports Garage functional. Before upload integration, collect:

```bash
sudo docker exec garage /garage status
sudo docker exec garage /garage layout show
sudo docker exec garage /garage bucket info todo-files
```

And perform a cross-site S3 write/read test. Do not paste secret keys.

## Commands & workflow executed by the agent

No lab VM commands were executed by the Arena sandbox in this turn. Repository workflow:

```bash
git status --short
git branch --show-current
git fetch origin --quiet
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
git diff --check
git add SITE_C_BackendContractAgreed.md docs/ROADMAP.md Context_General.md README.md infra/backend/migrations/001_add_notes_is_done.sql
git commit -m "Record agreed backend contract and app schema prerequisites"
git push origin arena/fa190166-virtualisation-projet
```

## Code & artifacts

| Path | Purpose |
|---|---|
| `SITE_C_BackendContractAgreed.md` | This agreed backend contract and prerequisite checklist |
| `docs/ROADMAP.md` | Updated next task: backend tasks CRUD against Galera |
| `Context_General.md` | Updated application DB name and backend contract state |
| `README.md` | Updated entry point |
| `infra/backend/migrations/001_add_notes_done.sql` | Recorded completion-column migration; applied by user as `done` |
| `app/frontend/index.html` | Existing static preview; not the backend |
| `infra/frontend/deploy-preview.sh` | Static preview installer; not backend deployment |

Proposed first backend implementation layout, not yet created except the migration file:

```text
app/backend/
  app.py
  db.py
  templates/
    base.html
    index.html
    select_user.html
  requirements.txt
  Dockerfile
tests/
  test_backend_contract.py
infra/backend/
  migrations/001_add_notes_done.sql  # recorded, applied by user
  stack.yaml later, with secrets and Traefik labels
```

## What is next

**Next task: `backend-tasks-crud-galera`.**

Scope:

1. Complete prerequisites P1–P4 above.
2. Implement a minimal Flask backend using PyMySQL and server-rendered Jinja2 HTML.
3. Add a user-selection form for pre-created `alice`/`bob`.
4. Implement:
   - `GET /` list selected user's tasks
   - `POST /tasks` create task
   - `POST /tasks/<id>/done` toggle `is_done`
   - `POST /tasks/<id>/delete` delete task
5. Use parameterized SQL and ownership checks.
6. Add a health endpoint, preferably `GET /healthz`, for later Swarm/Traefik checks.
7. Keep the UI plain HTML: no CSS, no JavaScript.
8. Add offline tests for route contract, HTML-only output, ownership scoping, and
   no-secret configuration.
9. Do not implement uploads yet.
10. Do not deploy to Swarm/Traefik until the DB-only backend passes local/worker tests.

Acceptance criteria for the next task:

- [x] `app.notes.done` exists and is verified (live column name, not `is_done`).
- [ ] `appuser` can connect over TCP and access only the intended application database.
- [ ] `alice` and `bob` exist and are selected by username, not hardcoded ID.
- [ ] Backend lists/creates/toggles/deletes only the selected user's tasks.
- [ ] All SQL is parameterized.
- [ ] No CSS/JS is emitted.
- [ ] No secret is committed.
- [ ] Offline tests pass.
- [ ] A new `SITE_C_*.md` handoff records implemented code, checks, and remaining blockers.
