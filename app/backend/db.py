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


class DatabaseError(RuntimeError):
    """Raised when the database cannot be reached or a query fails."""


class Database:
    def __init__(
        self,
        host: str,
        port: int,
        user: str,
        password: str,
        database: str = "app",
    ) -> None:
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.database = database

    @classmethod
    def from_env(cls) -> "Database":
        password = os.environ.get("DB_PASSWORD")
        if not password:
            raise RuntimeError("DB_PASSWORD is required; inject it privately at runtime")
        return cls(
            host=os.environ.get("DB_HOST", "172.16.3.11"),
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

        try:
            return pymysql.connect(
                host=self.host,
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
            raise DatabaseError("Could not connect to Galera") from exc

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
