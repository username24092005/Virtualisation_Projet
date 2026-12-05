"""Offline tests for the DB-backed HTML-only To-Do backend.

These tests do not contact Galera. They use an in-memory fake database for route
behavior and a fake PyMySQL module to prove SQL is parameterized and ownership-scoped.
"""
from __future__ import annotations

import os
import sys
import types
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "app" / "backend"
sys.path.insert(0, str(BACKEND))

try:
    import flask  # noqa: F401
    HAVE_FLASK = True
except ImportError:
    HAVE_FLASK = False

import db as backend_db

if HAVE_FLASK:
    import app as backend_app


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class FakeDatabase:
    """In-memory stand-in for app.users/app.notes with Galera-like ID steps."""

    def __init__(self):
        self.users = {
            7: {"id": 7, "username": "alice"},
            11: {"id": 11, "username": "bob"},
        }
        self.tasks = {}
        self.next_task_id = 101

    def list_selectable_users(self):
        return [
            user
            for user in sorted(self.users.values(), key=lambda u: u["username"])
            if user["username"] in backend_db.ALLOWED_USERNAMES
        ]

    def get_user(self, username):
        for user in self.users.values():
            if user["username"] == username:
                return dict(user)
        return None

    def list_tasks(self, user_id):
        rows = [dict(task) for task in self.tasks.values() if task["user_id"] == user_id]
        return sorted(rows, key=lambda t: (t["created_at"], t["id"]), reverse=True)

    def create_task(self, user_id, title, content):
        task_id = self.next_task_id
        self.next_task_id += 3  # Galera auto-increment offsets differ by node.
        self.tasks[task_id] = {
            "id": task_id,
            "user_id": user_id,
            "title": title,
            "content": content,
            "done": 0,
            "created_at": f"2026-12-04 00:00:{task_id % 60:02d}",
            "updated_at": f"2026-12-04 00:00:{task_id % 60:02d}",
        }
        return 1

    def toggle_task(self, task_id, user_id):
        task = self.tasks.get(task_id)
        if task is None or task["user_id"] != user_id:
            return 0
        task["done"] = 1 - task["done"]
        return 1

    def delete_task(self, task_id, user_id):
        task = self.tasks.get(task_id)
        if task is None or task["user_id"] != user_id:
            return 0
        del self.tasks[task_id]
        return 1


class FakeCursor:
    def __init__(self, log):
        self.log = log
        self.rowcount = 1

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params):
        self.log.append((sql, params))

    def fetchall(self):
        return []


class FakeConnection:
    def __init__(self, log):
        self.log = log
        self.closed = False

    def cursor(self):
        return FakeCursor(self.log)

    def close(self):
        self.closed = True


def fake_pymysql_modules(log):
    pymysql = types.ModuleType("pymysql")
    err = types.ModuleType("pymysql.err")
    cursors = types.ModuleType("pymysql.cursors")

    class MySQLError(Exception):
        pass

    err.MySQLError = MySQLError
    cursors.DictCursor = object
    pymysql.err = err
    pymysql.cursors = cursors
    pymysql.connect = lambda **kwargs: FakeConnection(log)
    return {
        "pymysql": pymysql,
        "pymysql.err": err,
        "pymysql.cursors": cursors,
    }


@unittest.skipUnless(HAVE_FLASK, "Flask is not installed")
class BackendRouteTests(unittest.TestCase):
    def setUp(self):
        self.db = FakeDatabase()
        self.app = backend_app.create_app(database=self.db, secret_key="test-only-secret")
        self.client = self.app.test_client()

    def select(self, username):
        return self.client.post("/select-user", data={"username": username})

    def assert_html_only(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["Content-Type"])
        parser = PageParser()
        parser.feed(response.get_data(as_text=True))
        for tag, attrs in parser.tags:
            self.assertNotIn(tag, {"style", "script", "link"})
            self.assertNotIn("style", attrs)
            self.assertFalse(any(key.startswith("on") for key in attrs))

    def test_healthz(self):
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(as_text=True), "ok\n")

    def test_index_requires_user_selection(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/select-user", response.headers["Location"])

    def test_select_user_page_is_html_only_and_lists_precreated_users(self):
        response = self.client.get("/select-user")
        self.assert_html_only(response)
        body = response.get_data(as_text=True)
        self.assertIn("alice", body)
        self.assertIn("bob", body)
        self.assertIn("not authentication", body)

    def test_select_alice_then_list_only_alice_tasks(self):
        self.db.create_task(7, "Alice task", "")
        self.db.create_task(11, "Bob task", "")
        response = self.select("alice")
        self.assertEqual(response.status_code, 302)
        response = self.client.get("/")
        self.assert_html_only(response)
        body = response.get_data(as_text=True)
        self.assertIn("Alice task", body)
        self.assertNotIn("Bob task", body)

    def test_create_task_uses_selected_user_and_optional_content(self):
        self.select("alice")
        response = self.client.post("/tasks", data={"title": "Buy milk"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/")
        tasks = self.db.list_tasks(7)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["title"], "Buy milk")
        self.assertEqual(tasks[0]["content"], "")
        self.assertEqual(tasks[0]["user_id"], 7)

    def test_create_task_requires_title(self):
        self.select("alice")
        response = self.client.post("/tasks", data={"title": "   "})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.db.list_tasks(7), [])

    def test_toggle_and_delete_are_post_only_and_redirect(self):
        self.select("alice")
        self.client.post("/tasks", data={"title": "Task"})
        task_id = self.db.list_tasks(7)[0]["id"]

        self.assertEqual(self.client.get(f"/tasks/{task_id}/done").status_code, 405)
        response = self.client.post(f"/tasks/{task_id}/done")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.db.tasks[task_id]["done"], 1)
        response = self.client.post(f"/tasks/{task_id}/done")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.db.tasks[task_id]["done"], 0)

        response = self.client.post(f"/tasks/{task_id}/delete")
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(task_id, self.db.tasks)

    def test_other_user_cannot_toggle_or_delete_task(self):
        self.select("alice")
        self.client.post("/tasks", data={"title": "Alice private task"})
        alice_task_id = self.db.list_tasks(7)[0]["id"]

        self.select("bob")
        self.assertEqual(self.client.post(f"/tasks/{alice_task_id}/done").status_code, 404)
        self.assertEqual(self.client.post(f"/tasks/{alice_task_id}/delete").status_code, 404)
        self.assertIn(alice_task_id, self.db.tasks)
        self.assertEqual(self.db.tasks[alice_task_id]["done"], 0)

    def test_unknown_user_selection_rejected(self):
        response = self.select("mallory")
        self.assertEqual(response.status_code, 400)
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)

    def test_error_pages_are_html_only(self):
        self.select("alice")
        response = self.client.post("/tasks/999999/delete")
        self.assertEqual(response.status_code, 404)
        parser = PageParser()
        parser.feed(response.get_data(as_text=True))
        for tag, attrs in parser.tags:
            self.assertNotIn(tag, {"style", "script", "link"})
            self.assertNotIn("style", attrs)
            self.assertFalse(any(key.startswith("on") for key in attrs))


class BackendSqlTests(unittest.TestCase):
    def test_sql_is_parameterized_and_ownership_scoped(self):
        log = []
        modules = fake_pymysql_modules(log)
        with mock.patch.dict(sys.modules, modules):
            db = backend_db.Database("172.16.3.11", 3306, "appuser", "secret", "app")
            db.create_task(7, "Title", "Details")
            db.toggle_task(101, 7)
            db.delete_task(101, 7)
            db.list_tasks(7)

        self.assertEqual(
            log[0],
            ("INSERT INTO notes (user_id, title, content) VALUES (%s, %s, %s)", (7, "Title", "Details")),
        )
        self.assertEqual(
            log[1],
            ("UPDATE notes SET done = 1 - done WHERE id = %s AND user_id = %s", (101, 7)),
        )
        self.assertEqual(
            log[2],
            ("DELETE FROM notes WHERE id = %s AND user_id = %s", (101, 7)),
        )
        self.assertIn("WHERE user_id = %s", log[3][0])
        self.assertEqual(log[3][1], (7,))
        for sql, params in log:
            self.assertIsInstance(params, tuple)
            self.assertNotIn("Title", sql)
            self.assertNotIn("101", sql)


class BackendFailoverTests(unittest.TestCase):
    def test_connect_tries_hosts_in_order_until_one_succeeds(self):
        attempted = []
        log = []
        modules = fake_pymysql_modules(log)
        pymysql_mod = modules["pymysql"]
        MySQLError = pymysql_mod.err.MySQLError

        def connect(**kwargs):
            attempted.append(kwargs["host"])
            if kwargs["host"] == "172.16.2.11":
                raise MySQLError("site A manager down")
            return FakeConnection(log)

        pymysql_mod.connect = connect
        with mock.patch.dict(sys.modules, modules):
            db = backend_db.Database(
                ["172.16.2.11", "172.16.1.11", "172.16.3.11"],
                3306, "appuser", "secret", "app",
            )
            db.list_tasks(7)
        self.assertEqual(attempted, ["172.16.2.11", "172.16.1.11"])
        self.assertEqual(log[-1][1], (7,))

    def test_connect_raises_when_all_hosts_fail(self):
        modules = fake_pymysql_modules([])
        pymysql_mod = modules["pymysql"]
        MySQLError = pymysql_mod.err.MySQLError

        def connect(**kwargs):
            raise MySQLError("all managers down")

        pymysql_mod.connect = connect
        with mock.patch.dict(sys.modules, modules):
            db = backend_db.Database(
                ["172.16.2.11", "172.16.1.11"], 3306, "appuser", "secret", "app",
            )
            with self.assertRaises(backend_db.DatabaseError):
                db.list_tasks(7)

    def test_db_hosts_env_parsed_and_trimmed(self):
        env = {"DB_PASSWORD": "secret", "DB_HOSTS": "172.16.2.11, 172.16.1.11 ,172.16.3.11"}
        with mock.patch.dict(os.environ, env, clear=True):
            db = backend_db.Database.from_env()
        self.assertEqual(db.hosts, ["172.16.2.11", "172.16.1.11", "172.16.3.11"])

    def test_db_host_single_host_backward_compatible(self):
        env = {"DB_PASSWORD": "secret", "DB_HOST": "172.16.3.11"}
        with mock.patch.dict(os.environ, env, clear=True):
            db = backend_db.Database.from_env()
        self.assertEqual(db.hosts, ["172.16.3.11"])

    def test_password_read_from_secret_file(self):
        import tempfile

        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as handle:
            handle.write("file-secret\n")
            path = handle.name
        try:
            with mock.patch.dict(os.environ, {"DB_PASSWORD_FILE": path}, clear=True):
                db = backend_db.Database.from_env()
            self.assertEqual(db.password, "file-secret")
        finally:
            os.unlink(path)


class BackendConfigTests(unittest.TestCase):
    def test_database_password_required_from_env(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                backend_db.Database.from_env()

    @unittest.skipUnless(HAVE_FLASK, "Flask is not installed")
    def test_secret_key_required(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                backend_app.create_app(database=FakeDatabase())

    @unittest.skipUnless(HAVE_FLASK, "Flask is not installed")
    def test_secret_key_read_from_secret_file(self):
        import tempfile

        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as handle:
            handle.write("file-secret-key\n")
            path = handle.name
        try:
            with mock.patch.dict(os.environ, {"SECRET_KEY_FILE": path}, clear=True):
                app = backend_app.create_app(database=FakeDatabase())
            self.assertEqual(app.config["SECRET_KEY"], "file-secret-key")
        finally:
            os.unlink(path)

    def test_migration_uses_live_done_column(self):
        sql = (ROOT / "infra" / "backend" / "migrations" / "001_add_notes_done.sql").read_text()
        self.assertIn("ADD COLUMN IF NOT EXISTS done", sql)
        self.assertNotIn("ADD COLUMN IF NOT EXISTS is_done", sql)
        self.assertIn("COLUMN_NAME='done'", sql)

    def test_dockerfile_runs_non_root_gunicorn(self):
        dockerfile = (BACKEND / "Dockerfile").read_text()
        self.assertIn("USER 10001:10001", dockerfile)
        self.assertIn("gunicorn", dockerfile)
        self.assertIn("app:create_app()", dockerfile)

    def test_smoke_script_is_present_and_copied(self):
        import ast

        smoke_path = BACKEND / "smoke.py"
        smoke = smoke_path.read_text()
        ast.parse(smoke)
        self.assertIn("PASS: health, select, create, list, toggle, ownership, delete", smoke)
        self.assertIn("smoke.py", (BACKEND / "Dockerfile").read_text())

    def test_swarm_runbook_bash_blocks_syntax(self):
        import re
        import subprocess
        import tempfile

        runbooks = ROOT / "docs" / "runbooks"
        for name in (
            "00-absolute-guide.md",
            "07-swarm-traefik-commands.md",
            "07-swarm-traefik-per-site-commands.md",
        ):
            text = (runbooks / name).read_text()
            blocks = re.findall(r"```bash\n(.*?)```", text, re.S)
            self.assertGreater(len(blocks), 0, name)
            for block in blocks:
                with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as handle:
                    handle.write(block)
                    path = handle.name
                try:
                    result = subprocess.run(
                        ["bash", "-n", path], capture_output=True, text=True
                    )
                    self.assertEqual(
                        result.returncode, 0, f"{name} bash block failed: {result.stderr}"
                    )
                finally:
                    os.unlink(path)


class SwarmStackConfigTests(unittest.TestCase):
    """The committed stack/dynamic files must match the live-verified FILE-provider fix."""

    def setUp(self):
        import yaml

        self.stack = yaml.safe_load((ROOT / "infra" / "backend" / "stack.yaml").read_text())
        self.dynamic = yaml.safe_load(
            (ROOT / "infra" / "backend" / "traefik-dynamic.yaml").read_text()
        )

    def test_traefik_uses_file_provider_not_swarm(self):
        command = self.stack["services"]["traefik"]["command"]
        self.assertIn("--providers.file.filename=/etc/traefik/dynamic.yaml", command)
        self.assertFalse(
            any("providers.swarm" in arg for arg in command),
            "Traefik on workers must not use the Swarm provider",
        )

    def test_traefik_does_not_mount_docker_socket(self):
        volumes = self.stack["services"]["traefik"].get("volumes", [])
        self.assertFalse(
            any("/var/run/docker.sock" in str(v) for v in volumes),
            "Traefik must not mount the Docker socket",
        )

    def test_config_is_traefik_dynamic_v2(self):
        self.assertIn("traefik_dynamic_v2", self.stack["configs"])
        sources = [c["source"] for c in self.stack["services"]["traefik"]["configs"]]
        self.assertIn("traefik_dynamic_v2", sources)
        text = (ROOT / "infra" / "backend" / "stack.yaml").read_text()
        import re

        # No standalone old config name (must always be the _v2 suffix).
        self.assertIsNone(re.search(r"traefik_dynamic(?!_v2)", text))

    def test_dynamic_file_defines_todo_router_and_service(self):
        router = self.dynamic["http"]["routers"]["todo"]
        self.assertEqual(router["rule"], "Host(`todo.cluster.lan`)")
        self.assertIn("websecure", router["entryPoints"])
        self.assertEqual(router["service"], "todo")
        servers = self.dynamic["http"]["services"]["todo"]["loadBalancer"]["servers"]
        self.assertEqual(servers[0]["url"], "http://todo_app:8000")
        self.assertTrue(self.dynamic["tls"]["certificates"])

    def test_app_placement_and_failover_contract(self):
        app = self.stack["services"]["app"]
        self.assertEqual(app["image"], "backend:DEPLOY_TAG")
        self.assertEqual(app["deploy"]["replicas"], 3)
        self.assertEqual(app["deploy"]["placement"]["max_replicas_per_node"], 1)
        self.assertEqual(app["environment"]["DB_HOSTS"], "172.16.2.11,172.16.1.11,172.16.3.11")
        self.assertEqual(app["environment"]["DB_PASSWORD_FILE"], "/run/secrets/db_password")


if __name__ == "__main__":
    unittest.main()
