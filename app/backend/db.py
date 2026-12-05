"""PyMySQL data access for the HTML-only To-Do backend.

The first backend milestone is DB-only: tasks are rows in ``app.notes``.
Uploads/Garage are intentionally not implemented here yet.

All SQL is parameterized. Task mutation is always scoped to the selected user:
``WHERE id = %s AND user_id = %s``. Galera auto-increment IDs are never assumed.
"""

from __future__ import annotations

import os
from typing import Any

ALLOWED_USERNAMES = ("alice", "bob")

# Galera managers tried in order when DB_HOSTS is not provided. Keeping the three
# LAN IPs here means a shared Swarm replica can reach a surviving manager if its
# own site's manager is down.
DEFAULT_DB_HOSTS = ("172.16.2.11", "172.16.1.11", "172.16.3.11")


class DatabaseError(RuntimeError):
    """Raised when the database cannot be reached or a query fails."""


def read_secret(env_var: str, file_env_var: str, default_file: str) -> str | None:
    """Return a secret from an env var, or from a Swarm-secret file.

    Precedence: explicit env var > ``*_FILE`` env var path > default secret path.
    Swarm mounts secrets at ``/run/secrets/<name>``; reading from a file keeps the
    value out of ``docker inspect`` env and out of Git/stack files (audit S3).
    """
    value = os.environ.get(env_var)
    if value:
        return value
    file_path = os.environ.get(file_env_var) or default_file
    if file_path and os.path.isfile(file_path):
        with open(file_path, "r", encoding="utf-8") as handle:
            return handle.read().strip()
    return None


def parse_hosts(raw: str | None) -> list[str]:
    """Split a comma-separated host list, trimming whitespace and empties."""
    if not raw:
        return []
    return [host.strip() for host in raw.split(",") if host.strip()]


class Database:
    def __init__(
        self,
        host: str | list[str] | tuple[str, ...],
        port: int,
        user: str,
        password: str,
        database: str = "app",
    ) -> None:
        # Accept a single host string (possibly comma-separated) or a list/tuple.
        if isinstance(host, str):
            self.hosts = parse_hosts(host) or list(DEFAULT_DB_HOSTS)
        else:
            self.hosts = [h for h in host if h] or list(DEFAULT_DB_HOSTS)
        self.host = self.hosts[0]
        self.port = port
        self.user = user
        self.password = password
        self.database = database

    @classmethod
    def from_env(cls) -> "Database":
        password = read_secret("DB_PASSWORD", "DB_PASSWORD_FILE", "/run/secrets/db_password")
        if not password:
            raise RuntimeError("DB_PASSWORD is required; inject it privately at runtime")
        hosts = parse_hosts(os.environ.get("DB_HOSTS"))
        if not hosts:
            hosts = parse_hosts(os.environ.get("DB_HOST")) or list(DEFAULT_DB_HOSTS)
        return cls(
            host=hosts,
            port=int(os.environ.get("DB_PORT", "3306")),
            user=os.environ.get("DB_USER", "appuser"),
            password=password,
            database=os.environ.get("DB_NAME", "app"),
        )

    def _connect(self):
        try:
            import pymysql
            from pymysql.cursors import DictCursor
        except ImportError as exc:  # pragma: no cover - production installs PyMySQL
            raise DatabaseError("PyMySQL is not installed") from exc

        last_error: Exception | None = None
        for host in self.hosts:
            try:
                return pymysql.connect(
                    host=host,
                    port=self.port,
                    user=self.user,
                    password=self.password,
                    database=self.database,
                    charset="utf8mb4",
                    cursorclass=DictCursor,
                    autocommit=True,
                    connect_timeout=5,
                    read_timeout=10,
                    write_timeout=10,
                )
            except pymysql.err.MySQLError as exc:
                last_error = exc
                continue
        raise DatabaseError("Could not connect to any Galera manager") from last_error

    def _run(self, sql: str, params: tuple[Any, ...] = (), fetch: bool = False):
        try:
            import pymysql
        except ImportError as exc:  # pragma: no cover
            raise DatabaseError("PyMySQL is not installed") from exc

        connection = self._connect()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, params)
                if fetch:
                    return cursor.fetchall()
                return cursor.rowcount
        except pymysql.err.MySQLError as exc:
            raise DatabaseError("Database query failed") from exc
        finally:
            connection.close()

    def list_selectable_users(self) -> list[dict[str, Any]]:
        return self._run(
            "SELECT id, username FROM users WHERE username IN (%s, %s) ORDER BY username",
            ALLOWED_USERNAMES,
            fetch=True,
        )

    def get_user(self, username: str) -> dict[str, Any] | None:
        rows = self._run(
            "SELECT id, username FROM users WHERE username = %s",
            (username,),
            fetch=True,
        )
        return rows[0] if rows else None

    def list_tasks(self, user_id: int) -> list[dict[str, Any]]:
        return self._run(
            "SELECT id, title, content, done, created_at, updated_at "
            "FROM notes WHERE user_id = %s ORDER BY created_at DESC, id DESC",
            (user_id,),
            fetch=True,
        )

    def create_task(self, user_id: int, title: str, content: str) -> int:
        return self._run(
            "INSERT INTO notes (user_id, title, content) VALUES (%s, %s, %s)",
            (user_id, title, content),
        )

    def toggle_task(self, task_id: int, user_id: int) -> int:
        return self._run(
            "UPDATE notes SET done = 1 - done WHERE id = %s AND user_id = %s",
            (task_id, user_id),
        )

    def delete_task(self, task_id: int, user_id: int) -> int:
        return self._run(
            "DELETE FROM notes WHERE id = %s AND user_id = %s",
            (task_id, user_id),
        )
