---
site: C
task_id: backend-tasks-crud-galera
step: 6
status: completed
next_task: swarm-traefik-shared-app
artifact_path: SITE_C_BackendTasksCrud.md
pushed: true
---

# Site C — HTML-only tasks backend implemented, live verification pending

> Superseded as the active handoff by
> [SITE_C_BackendAllSitesReported.md](SITE_C_BackendAllSitesReported.md): the temporary
> backend is now user-reported successful on A/B/C. This file remains the implementation
> and offline-test record.

## Mental model & goal

The static previews proved the worker/web path. This task adds the first real
application layer: a Flask backend that stores tasks in Galera. The backend is
implemented and offline-tested in the repo, but it has **not** been deployed to a
worker or connected to the live Galera cluster from the Arena sandbox.

The next gate is a short live prerequisite check on **manager-c**, then a temporary
worker-only backend test. Swarm/Traefik/HTTPS remain later.

## What the user verified on manager-c

User-pasted output confirms:

1. `appuser'@'172.16.%` has the intended limited grants on the real application DB:

   ```text
   GRANT USAGE ON *.* TO `appuser`@`172.16.%`
   GRANT SELECT, INSERT, UPDATE, DELETE ON `app`.* TO `appuser`@`172.16.%`
   ```

   The `SHOW GRANTS` output also included a password hash. That hash is intentionally
   **not** stored in this repo. Rotate lab passwords before the security audit.

2. The completion column exists. The live column name is **`done`**, not the earlier
   proposed `is_done`:

   ```text
   done tinyint(1) NO 0
   ```

3. `DESCRIBE app.notes` confirms the first backend can insert tasks without categories:

   | Column | Fact relevant to backend |
   |---|---|
   | `id` | auto-increment; never hardcode IDs under Galera |
   | `user_id` | NOT NULL; supplied from selected user |
   | `category_id` | nullable; backend inserts NULL by omitting it |
   | `title` | varchar(200), NOT NULL; backend requires non-empty title ≤ 200 chars |
   | `content` | text, NOT NULL; backend always supplies a string, empty if omitted |
   | `is_pinned` | default 0; not used as completion state |
   | `created_at` | default current_timestamp() |
   | `updated_at` | default current_timestamp() on update current_timestamp() |
   | `done` | tinyint(1), NOT NULL, default 0; toggled by `/tasks/<id>/done` |

Still not verified in this turn:

- `alice` and `bob` exist in `app.users`.
- Galera health recheck: size 3 / Primary / Synced / ON.
- `appuser` can connect over TCP to `172.16.3.11:3306` and query `app.notes`.

## What was implemented

Backend source:

```text
app/backend/
  app.py                 Flask routes, session user selection, PRG redirects
  db.py                  PyMySQL access, parameterized SQL, ownership scoping
  templates/
    base.html            Plain HTML shell, no CSS/JS
    select_user.html     alice/bob selection form
    index.html           list/add/toggle/delete forms
    error.html           plain HTML error page
  requirements.txt       Flask, Gunicorn, PyMySQL; boto3 deferred
  smoke.py               live container smoke test: health/select/create/list/toggle/ownership/delete
  Dockerfile             python:3.12-slim, non-root UID 10001, Gunicorn on :8000
```

Commands-only all-site edition:

```text
docs/runbooks/06-backend-commands.md
```

Migration record:

```text
infra/backend/migrations/001_add_notes_done.sql
```

The migration is marked as already applied by the user. It uses the live column name
`done` and `ADD COLUMN IF NOT EXISTS` so it is safe as a recorded migration. Do not
re-run DDL casually on multiple Galera nodes.

Routes implemented:

```text
GET  /healthz                 -> plain-text ok, for later Swarm/Traefik checks
GET  /                        -> redirect to /select-user if no user selected
GET  /select-user             -> pre-created user selection form
POST /select-user             -> set signed session cookie, redirect /
POST /logout                  -> clear session, redirect /select-user
GET  /                        -> list selected user's tasks
POST /tasks                   -> create task
POST /tasks/<id>/done         -> toggle done
POST /tasks/<id>/delete       -> delete task
```

Security/behavior decisions:

- User selection is **not authentication**. The UI says so.
- Session cookie is signed with `SECRET_KEY`; HttpOnly and SameSite=Lax.
- Task toggle/delete always use `WHERE id = %s AND user_id = %s`.
- All SQL is parameterized. No string interpolation of user input into SQL.
- Users are looked up by username; no hardcoded Galera IDs.
- No CSS, no JavaScript, no external stylesheets/scripts.
- Uploads are not implemented yet. `boto3` is deferred to the uploads milestone.
- Runtime secrets are required from environment variables: `SECRET_KEY`, `DB_PASSWORD`.
  Optional DB env vars: `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_NAME`.

## Offline verification executed by the agent

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
cd app/backend
SECRET_KEY=test-only DB_PASSWORD=test-only python3 -m gunicorn --check-config --bind 127.0.0.1:8000 'app:create_app()'
```

Result:

```text
Ran 23 tests
OK
Gunicorn config check passed
```

The suite also passes without Flask installed; Flask-dependent route tests skip cleanly.
With `app/backend/requirements.txt` installed, all 23 tests run.

The tests cover:

- route contract and POST/redirect/GET behavior
- alice/bob selection and session scoping
- create/list/toggle/delete
- ownership: bob cannot toggle/delete alice's task
- HTML-only output: no `style`, `script`, `link`, inline `style`, or `on*` handlers
- parameterized SQL and ownership-scoped UPDATE/DELETE
- required runtime secrets
- migration uses live `done` column
- Dockerfile runs non-root Gunicorn
- live smoke script is present, syntactically valid, and copied into the image

No lab VM commands were executed by the Arena sandbox. No live Galera connection was made.

## Next command step — run on manager-c

Use the **manager-c Ubuntu shell**. This block checks the remaining live prerequisites.
The `appuser` password prompt is hidden; do not paste the password.

```bash
hostname

sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SELECT id, username, role FROM app.users WHERE username IN ('alice','bob');"

sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SHOW STATUS WHERE Variable_name IN ('wsrep_cluster_size','wsrep_cluster_status','wsrep_local_state_comment','wsrep_ready');"

read -rsp 'appuser password (input hidden): ' APP_PW; echo
sudo docker exec galera mariadb -uappuser -p"$APP_PW" -h 172.16.3.11 --protocol=TCP \
  -e "SELECT COUNT(*) AS notes_count FROM app.notes; SHOW DATABASES;"
unset APP_PW
```

Expected:

- One row each for `alice` and `bob`. If either is missing, stop and seed the missing
  pre-created user before backend testing. Do not assume their IDs.
- Galera:

  ```text
  wsrep_cluster_size = 3
  wsrep_cluster_status = Primary
  wsrep_local_state_comment = Synced
  wsrep_ready = ON
  ```

- The TCP query returns a count from `app.notes`.
- `SHOW DATABASES` as `appuser` shows only databases it may access, normally
  `information_schema` and `app`. It must not gain access to unrelated application DBs.

If all of that passes, the next task is `backend-live-prereq-and-worker-test`:
build/run the backend temporarily on **worker-c**, point it at manager-c Galera, and
verify HTML-only CRUD through the gateway/Windows tunnel. Do not deploy Swarm/Traefik yet.

For the full per-site command sequence, use
[docs/runbooks/06-backend-commands.md](docs/runbooks/06-backend-commands.md).

## Acceptance checklist for this task

- [x] Backend contract recorded and aligned to live DB `app`.
- [x] `appuser` grants on `app` verified by user output.
- [x] Completion column verified as `app.notes.done`.
- [x] Flask/Gunicorn/PyMySQL backend implemented.
- [x] HTML-only templates, no CSS/JS.
- [x] Pre-created alice/bob selection, explicitly not real security.
- [x] Parameterized SQL and ownership-scoped mutations.
- [x] Offline tests pass.
- [ ] `alice`/`bob` existence verified in live `app.users`.
- [ ] Galera health rechecked.
- [ ] `appuser` TCP connection and limited database visibility verified.
- [ ] Temporary worker-c backend test passes.
- [ ] New handoff records live test evidence and next Swarm/Traefik task.

## What is next

**Next task: `backend-live-prereq-and-worker-test`.**

Scope after the manager-c block passes:

1. On worker-c, build or run the backend image/container with private runtime env vars.
2. Use `DB_HOST=172.16.3.11`, `DB_NAME=app`, `DB_USER=appuser`, private `DB_PASSWORD`,
   private `SECRET_KEY`.
3. Expose a temporary worker-only port, for example `8081`, without changing Swarm,
   firewall, Galera, or Garage configuration.
4. Verify `GET /healthz`, user selection, create/list/toggle/delete, and cross-user
   ownership protection.
5. Verify the row appears in Galera and replicates to another manager.
6. Record evidence in a new `SITE_C_*.md` handoff.
7. Only then move to shared Swarm service + Traefik HTTPS/redirect/rolling update.
