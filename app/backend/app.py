"""Flask HTML-only To-Do backend backed by Galera.

Contract:
    GET  /                    -> list selected user's tasks
    POST /tasks               -> create task
    POST /tasks/<id>/done     -> toggle complete/incomplete
    POST /tasks/<id>/delete   -> delete task

Identity is pre-created alice/bob selection, explicitly not real security.
No CSS and no JavaScript are emitted.
"""

from __future__ import annotations

from flask import Flask, abort, redirect, render_template, request, session, url_for

from db import ALLOWED_USERNAMES, Database, DatabaseError, read_secret


def create_app(database=None, secret_key: str | None = None) -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = secret_key or read_secret(
        "SECRET_KEY", "SECRET_KEY_FILE", "/run/secrets/secret_key"
    )
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("SECRET_KEY is required; inject it privately at runtime")
    app.config["DATABASE"] = database if database is not None else Database.from_env()
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )

    def current_user():
        user_id = session.get("user_id")
        username = session.get("username")
        if user_id is None or username is None:
            return None
        return {"id": user_id, "username": username}

    def require_user():
        user = current_user()
        if user is None:
            abort(403, description="Select alice or bob first.")
        return user

    @app.get("/healthz")
    def healthz():
        return "ok\n", 200, {"Content-Type": "text/plain; charset=utf-8"}

    @app.get("/")
    def index():
        user = current_user()
        if user is None:
            return redirect(url_for("select_user"))
        tasks = app.config["DATABASE"].list_tasks(user["id"])
        return render_template("index.html", user=user, tasks=tasks)

    @app.get("/select-user")
    def select_user():
        users = app.config["DATABASE"].list_selectable_users()
        return render_template(
            "select_user.html",
            users=users,
            allowed_usernames=ALLOWED_USERNAMES,
        )

    @app.post("/select-user")
    def choose_user():
        username = request.form.get("username", "")
        if username not in ALLOWED_USERNAMES:
            abort(400, description="Choose alice or bob.")
        user = app.config["DATABASE"].get_user(username)
        if user is None:
            abort(400, description="That pre-created user does not exist yet.")
        session.clear()
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        return redirect(url_for("index"))

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("select_user"))

    @app.post("/tasks")
    def create_task():
        user = require_user()
        title = (request.form.get("title") or "").strip()
        content = (request.form.get("content") or "").strip()
        if not title:
            abort(400, description="Task title is required.")
        if len(title) > 200:
            abort(400, description="Task title must be 200 characters or fewer.")
        app.config["DATABASE"].create_task(user["id"], title, content)
        return redirect(url_for("index"))

    @app.post("/tasks/<int:task_id>/done")
    def toggle_task(task_id: int):
        user = require_user()
        changed = app.config["DATABASE"].toggle_task(task_id, user["id"])
        if changed == 0:
            abort(404, description="Task not found for the selected user.")
        return redirect(url_for("index"))

    @app.post("/tasks/<int:task_id>/delete")
    def delete_task(task_id: int):
        user = require_user()
        changed = app.config["DATABASE"].delete_task(task_id, user["id"])
        if changed == 0:
            abort(404, description="Task not found for the selected user.")
        return redirect(url_for("index"))

    @app.errorhandler(DatabaseError)
    def database_error(_error):
        return (
            render_template(
                "error.html",
                code=503,
                message="Database unavailable. Check Galera health and appuser credentials.",
            ),
            503,
        )

    @app.errorhandler(400)
    def bad_request(error):
        return render_template("error.html", code=400, message=error.description), 400

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("error.html", code=403, message=error.description), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("error.html", code=404, message=error.description), 404

    return app
