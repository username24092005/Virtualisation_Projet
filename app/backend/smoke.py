"""Live smoke test for the temporary backend container.

Run inside the backend container, where DB_* and SECRET_KEY are already injected:

    sudo docker exec todo-backend-dev python smoke.py

It exercises the real HTTP routes and the real Galera database:
health, alice selection, create, list, toggle, bob ownership protection, delete.
It creates and then deletes its own temporary task. It does not print secrets.
"""

from __future__ import annotations

import http.cookiejar
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import pymysql

BASE_URL = os.environ.get("SMOKE_BASE_URL", "http://127.0.0.1:8000")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


cookie_jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(
    NoRedirect(),
    urllib.request.HTTPCookieProcessor(cookie_jar),
)


def request(method: str, path: str, data=None, expected: int | None = None):
    body = None
    headers = {}
    if data is not None:
        body = urllib.parse.urlencode(data).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(BASE_URL + path, data=body, headers=headers, method=method)
    try:
        with opener.open(req, timeout=10) as response:
            code = response.status
            content = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        code = error.code
        content = error.read().decode("utf-8", errors="replace")
    if expected is not None and code != expected:
        raise SystemExit(
            f"FAIL {method} {path}: expected HTTP {expected}, got {code}\n{content[:500]}"
        )
    return code, content


def query(sql: str, params=()):
    connection = pymysql.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", "3306")),
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ.get("DB_NAME", "app"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
        connect_timeout=5,
        read_timeout=10,
        write_timeout=10,
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall()
    finally:
        connection.close()


def main() -> int:
    request("GET", "/healthz", expected=200)

    request("POST", "/select-user", {"username": "alice"}, expected=302)
    title = f"Smoke {os.environ.get('HOSTNAME', 'container')} {int(time.time())}"
    request(
        "POST",
        "/tasks",
        {"title": title, "content": "created by smoke.py; will be deleted"},
        expected=302,
    )
    _code, html = request("GET", "/", expected=200)
    if title not in html:
        raise SystemExit("FAIL: created task was not listed for alice")

    rows = query(
        "SELECT n.id, n.done FROM notes n "
        "JOIN users u ON n.user_id = u.id "
        "WHERE u.username = %s AND n.title = %s",
        ("alice", title),
    )
    if len(rows) != 1:
        raise SystemExit(f"FAIL: expected exactly one smoke task in Galera, found {len(rows)}")
    task_id = rows[0]["id"]

    request("POST", f"/tasks/{task_id}/done", expected=302)
    rows = query("SELECT done FROM notes WHERE id = %s", (task_id,))
    if rows[0]["done"] != 1:
        raise SystemExit("FAIL: task was not marked complete")

    request("POST", f"/tasks/{task_id}/done", expected=302)
    rows = query("SELECT done FROM notes WHERE id = %s", (task_id,))
    if rows[0]["done"] != 0:
        raise SystemExit("FAIL: task was not marked incomplete")

    request("POST", "/select-user", {"username": "bob"}, expected=302)
    request("POST", f"/tasks/{task_id}/done", expected=404)
    request("POST", f"/tasks/{task_id}/delete", expected=404)
    rows = query("SELECT id FROM notes WHERE id = %s", (task_id,))
    if not rows:
        raise SystemExit("FAIL: bob was able to delete alice's task")

    request("POST", "/select-user", {"username": "alice"}, expected=302)
    request("POST", f"/tasks/{task_id}/delete", expected=302)
    rows = query("SELECT id FROM notes WHERE id = %s", (task_id,))
    if rows:
        raise SystemExit("FAIL: alice's smoke task was not deleted")

    print("PASS: health, select, create, list, toggle, ownership, delete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
