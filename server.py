"""ЛР3 + ЛР4: учебный REST API Готэма, Flask и PostgreSQL."""

import argparse
import math
import os
import re
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from flask import Flask, g, request, jsonify, send_file
from werkzeug.exceptions import HTTPException
from notify import notify_dispatch
from time_words import InputError, time_to_words

ROOT = Path(__file__).parent
ALL = ("USER", "OPERATOR", "ADMIN")
STAFF = ("OPERATOR", "ADMIN")
FIELDS = {
    "full_name": "fullName",
    "email_confirmed": "emailConfirmed",
    "is_blocked": "isBlocked",
}


def project(row, keys):
    if not row:
        return {}
    return {
        FIELDS.get(k, k): (v.isoformat() if isinstance(v, datetime) else v)
        for k, v in row.items()
        if k in keys.split()
    }


def resource(row):
    return project(row, "id email full_name role email_confirmed")


class ApiError(Exception):
    def __init__(self, status, code, message, field=None):
        self.status, self.code, self.message = status, code, message
        self.details = [{"field": field, "message": message}] if field else []


def fail(status, code, message, field=None):
    raise ApiError(status, code, message, field)


def valid(message, field=None):
    fail(400, "VALIDATION_ERROR", message, field)


def uid(value, field="id"):
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        valid("Ожидается UUID", field)


def text(value, field, limit=200, minimum=1):
    if not isinstance(value, str) or not minimum <= len(value.strip()) <= limit:
        valid(f"Строка от {minimum} до {limit} символов", field)
    return value.strip()


def email(value):
    value = text(value, "email", 320).lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        valid("Некорректный email", "email")
    return value


def password(value, field="password"):
    if (
        not isinstance(value, str)
        or not 8 <= len(value) <= 128
        or not any(c.isalpha() for c in value)
        or not any(c.isdigit() for c in value)
    ):
        valid("Пароль: 8–128 символов, минимум буква и цифра", field)
    return value


def boolean(value, field):
    if type(value) is not bool:
        valid("Ожидается boolean", field)
    return value


def body(allowed, required=()):
    if request.mimetype != "application/json":
        fail(415, "UNSUPPORTED_MEDIA_TYPE", "Ожидается application/json")
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        valid("Ожидается JSON object")
    if set(data) - set(allowed):
        valid("Неизвестные поля: " + ", ".join(sorted(set(data) - set(allowed))))
    for key in required:
        if key not in data:
            valid("Обязательное поле", key)
    if not data:
        valid("Пустое тело запроса")
    return data


def one(query, params=()):
    return g.db.execute(query, params).fetchone()


def many(query, params=()):
    return g.db.execute(query, params).fetchall()


def get(table, id, code, lock=False):
    # table is always a hard-coded identifier selected by the application.
    row = one(
        f"SELECT * FROM {table} WHERE id=%s" + (" FOR UPDATE" if lock else ""),
        (uid(id),),
    )
    if not row:
        fail(404, code, "Запись не найдена")
    return row


def shared_lock():
    g.db.execute("SELECT pg_advisory_xact_lock(2520)")


def ok(value, status=200):
    return jsonify(data=value), status


def update(table, id, changes):
    keys = list(changes)
    values = list(changes.values())
    return one(
        f"UPDATE {table} SET "
        + ", ".join(k + "=%s" for k in keys)
        + " WHERE id=%s RETURNING *",
        (*values, id),
    )


class RateLimitMiddleware:
    """Скользящее окно по IP; счётчик защищён от параллельных запросов."""

    def __init__(self, limit, window):
        self.limit, self.window = limit, window
        self.hits = {}
        self.lock = threading.Lock()

    def __call__(self):
        if not request.path.startswith("/api/"):
            return
        now = time.monotonic()
        key = request.remote_addr or "local"
        with self.lock:
            # Удаляем устаревшие ключи, чтобы таблица не росла бесконечно.
            self.hits = {
                k: q for k, q in self.hits.items() if q and now - q[-1] < self.window
            }
            q = self.hits.setdefault(key, deque())
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= self.limit:
                response = jsonify(
                    error={
                        "code": "TOO_MANY_REQUESTS",
                        "message": "Слишком много запросов",
                        "details": [],
                    }
                )
                response.status_code = 429
                response.headers["Retry-After"] = str(
                    max(1, math.ceil(self.window - (now - q[0])))
                )
                return response
            q.append(now)


class AccessMiddleware:
    """Проверка роли до вызова контроллера; ошибки 401 и 403."""

    def __init__(self, app):
        self.app = app

    def __call__(self):
        view = self.app.view_functions.get(request.endpoint)
        roles = getattr(view, "roles", None)
        if roles is None:
            return
        g.db = psycopg.connect(
            self.app.config["DATABASE_URL"],
            row_factory=dict_row,
            options="-csearch_path=gotham,public -ctimezone=UTC",
        )
        if request.method not in ("GET", "HEAD"):
            shared_lock()
        g.user = None
        header = request.headers.get("X-User-Id")
        if header:
            try:
                id = str(UUID(header))
            except ValueError:
                fail(401, "UNAUTHORIZED", "Некорректный X-User-Id")
            user = one("SELECT * FROM accounts WHERE id=%s", (id,))
            if user and user["is_blocked"]:
                fail(403, "ACCOUNT_BLOCKED", "Учётная запись заблокирована")
            if user and user["is_logged_in"]:
                g.user = user
        if header and not g.user:
            fail(401, "UNAUTHORIZED", "Нет активного входа")
        if roles == "PUBLIC":
            return
        if roles == "GUEST":
            if g.user:
                fail(403, "ALREADY_AUTHENTICATED", "Сначала выйдите из системы")
            return
        if not g.user:
            fail(401, "UNAUTHORIZED", "Требуется вход")
        if g.user["role"] not in roles:
            fail(403, "FORBIDDEN", "Недостаточно прав")


def create_app(config=None):
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.config.update(
        DATABASE_URL=os.getenv("DATABASE_URL", "dbname=gotham"),
        MAX_CONTENT_LENGTH=65536,
        RATE_LIMIT=int(os.getenv("RATE_LIMIT", "60")),
        RATE_WINDOW=60,
        SMTP_HOST=os.getenv("SMTP_HOST"),
    )
    if config:
        app.config.update(config)
    app.before_request(
        RateLimitMiddleware(app.config["RATE_LIMIT"], app.config["RATE_WINDOW"])
    )
    app.before_request(AccessMiddleware(app))

    @app.after_request
    def finish(response):
        db = getattr(g, "db", None)
        if db:
            if response.status_code < 400:
                db.commit()
                notice = getattr(g, "notice", None)
                if notice and app.config["SMTP_HOST"]:
                    try:
                        notify_dispatch(app.config["SMTP_HOST"], notice)
                    except (OSError, ValueError):
                        app.logger.exception("Ошибка SMTP для заявки %s", notice["id"])
            else:
                db.rollback()
        return response

    @app.teardown_request
    def close(exc):
        db = getattr(g, "db", None)
        if db:
            db.close()

    @app.errorhandler(ApiError)
    def api_error(exc):
        return jsonify(
            error={"code": exc.code, "message": exc.message, "details": exc.details}
        ), exc.status

    @app.errorhandler(psycopg.errors.UniqueViolation)
    def duplicate(exc):
        constraints = {
            "accounts_email_key": "EMAIL_ALREADY_EXISTS",
            "heroes_name_key": "HERO_ALREADY_EXISTS",
            "responses_incident_hero_uq": "HERO_ALREADY_ASSIGNED",
        }
        return api_error(
            ApiError(
                409,
                constraints.get(exc.diag.constraint_name, "CONFLICT"),
                "Данные уже существуют",
            )
        )

    @app.errorhandler(Exception)
    def error(exc):
        if isinstance(exc, HTTPException):
            codes = {
                404: "ROUTE_NOT_FOUND",
                405: "METHOD_NOT_ALLOWED",
                413: "BODY_TOO_LARGE",
                400: "VALIDATION_ERROR",
            }
            return api_error(
                ApiError(exc.code, codes.get(exc.code, "HTTP_ERROR"), exc.description)
            )
        app.logger.exception("Ошибка API")
        return api_error(ApiError(500, "INTERNAL_ERROR", "Внутренняя ошибка сервера"))

    def route(path, method, roles):
        def wrap(fn):
            fn.roles = roles
            app.add_url_rule("/api/v1" + path, fn.__name__, fn, methods=[method])
            return fn

        return wrap

    @route("/auth/register", "POST", "GUEST")
    def register():
        d = body(("email", "password", "fullName"), ("email", "password", "fullName"))
        row = one(
            "INSERT INTO accounts(email,password_hash,full_name,role) VALUES (%s,crypt(encode(digest(%s,'sha256'),'hex'),gen_salt('bf')),%s,'USER') RETURNING id,email",
            (
                email(d["email"]),
                password(d["password"]),
                text(d["fullName"], "fullName"),
            ),
        )
        return ok({"accountId": str(row["id"]), "email": row["email"]}, 201)

    @route("/auth/confirm-email", "POST", "GUEST")
    def confirm():
        d = body(("email",), ("email",))
        row = one(
            "SELECT * FROM accounts WHERE email=%s FOR UPDATE", (email(d["email"]),)
        )
        if not row:
            fail(404, "ACCOUNT_NOT_FOUND", "Учётная запись не найдена")
        if row["email_confirmed"]:
            fail(409, "EMAIL_ALREADY_CONFIRMED", "Email уже подтверждён")
        update("accounts", row["id"], {"email_confirmed": True})
        return ok({"emailConfirmed": True})

    @route("/auth/login", "POST", "GUEST")
    def login():
        d = body(("email", "password"), ("email", "password"))
        row = one(
            "SELECT * FROM accounts WHERE email=%s AND password_hash=crypt(encode(digest(%s,'sha256'),'hex'),password_hash) FOR UPDATE",
            (email(d["email"]), text(d["password"], "password", 128)),
        )
        if not row:
            fail(401, "INVALID_CREDENTIALS", "Неверный email или пароль")
        if row["is_blocked"]:
            fail(403, "ACCOUNT_BLOCKED", "Учётная запись заблокирована")
        if not row["email_confirmed"]:
            fail(403, "EMAIL_NOT_CONFIRMED", "Подтвердите email")
        update("accounts", row["id"], {"is_logged_in": True})
        return ok(
            {
                FIELDS.get(k, k): str(row[k])
                for k in ("id", "email", "full_name", "role")
            }
        )

    @route("/auth/password-reset", "POST", "GUEST")
    def reset_password():
        d = body(("email", "newPassword"), ("email", "newPassword"))
        e = email(d["email"])
        pw = password(d["newPassword"], "newPassword")
        row = one("SELECT * FROM accounts WHERE email=%s FOR UPDATE", (e,))
        if not row:
            fail(404, "ACCOUNT_NOT_FOUND", "Учётная запись не найдена")
        if not row["email_confirmed"]:
            fail(403, "EMAIL_NOT_CONFIRMED", "Подтвердите email")
        g.db.execute(
            "UPDATE accounts SET password_hash=crypt(encode(digest(%s,'sha256'),'hex'),gen_salt('bf')),is_logged_in=false WHERE id=%s",
            (pw, row["id"]),
        )
        return ok({"passwordChanged": True})

    @route("/account", "GET", ALL)
    def profile():
        return ok(resource(g.user))

    @route("/auth/logout", "POST", ALL)
    def logout():
        update("accounts", g.user["id"], {"is_logged_in": False})
        return ok({"loggedOut": True})

    ADMIN = ("ADMIN",)
    FIELDS.update(
        {
            "sort_order": "sortOrder",
            "created_at": "createdAt",
            "updated_at": "updatedAt",
            "created_by": "createdBy",
            "status_code": "status",
            "danger_level_code": "dangerLevel",
            "resolved_at": "resolvedAt",
            "assigned_at": "assignedAt",
            "finished_at": "finishedAt",
            "is_available": "isAvailable",
        }
    )

    def missing():
        fail(404, "NOT_FOUND", "Запись не найдена")

    def item(table, key):
        return get(table, key, "NOT_FOUND")

    def conflict(code, msg):
        fail(409, code, msg)

    def denied():
        fail(403, "FORBIDDEN", "Недостаточно прав")

    def choice(v, allowed, k):
        if not isinstance(v, str) or v not in allowed:
            valid("Недопустимое значение", k)
        return v

    def add(table, fields):
        names = ",".join(fields)
        placeholders = ",".join(["%s"] * len(fields))
        return one(
            f"INSERT INTO {table} ({names}) VALUES ({placeholders}) RETURNING *",
            tuple(fields.values()),
        )

    def remove(table, key):
        g.db.execute(f"DELETE FROM {table} WHERE id=%s", (key,))
        return ok({"deleted": True})

    @route("/incident-statuses", "GET", "PUBLIC")
    def statuses():
        return ok(
            [
                project(r, "code title sort_order")
                for r in many("SELECT * FROM incident_statuses ORDER BY sort_order")
            ]
        )

    @route("/danger-levels", "GET", "PUBLIC")
    def levels():
        return ok(
            [
                project(r, "code title weight sort_order")
                for r in many("SELECT * FROM danger_levels ORDER BY sort_order")
            ]
        )

    summary = "id title district danger_level_code status_code created_at"
    dangers = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
    moves = {
        "NEW": ["IN_PROGRESS", "REJECTED"],
        "IN_PROGRESS": ["REJECTED", "HERO_ON_SITE"],
        "HERO_ON_SITE": ["RESOLVED"],
        "RESOLVED": [],
        "REJECTED": [],
    }

    def incident_data(create):
        keys = ["title", "description", "district", "dangerLevel"]
        d = body(keys, keys if create else [])
        fields = {
            k: text(d[k], k, n)
            for k, n in [("title", 200), ("description", 5000), ("district", 100)]
            if k in d
        }
        if "dangerLevel" in d:
            fields["danger_level_code"] = choice(
                d["dangerLevel"], dangers, "dangerLevel"
            )
        return fields

    def editable(key):
        r = item("incidents", key)
        if g.user["role"] == "USER":
            if r["created_by"] != g.user["id"]:
                denied()
            if r["status_code"] != "NEW":
                conflict("INCIDENT_LOCKED", "Заявка уже принята")
        return r

    @route("/incidents", "GET", "PUBLIC")
    def incidents():
        cond = []
        args = []
        for k, v in request.args.items():
            col = {
                "district": "district",
                "status": "status_code",
                "dangerLevel": "danger_level_code",
            }.get(k)
            if not col:
                valid("Неизвестный параметр", k)
            cond.append(col + "=%s")
            args.append(
                text(v, k, 100)
                if k == "district"
                else choice(v, moves if k == "status" else dangers, k)
            )
        where = " WHERE " + " AND ".join(cond) if cond else ""
        return ok(
            [
                project(r, summary)
                for r in many(
                    "SELECT * FROM incidents" + where + " ORDER BY created_at DESC,id",
                    args,
                )
            ]
        )

    @route("/incidents/<incidentId>", "GET", "PUBLIC")
    def incident(incidentId):
        r = one("SELECT * FROM incidents WHERE id=%s", (uid(incidentId),))
        if not r:
            return ok({})
        return ok(
            dict(
                project(r, summary + " description created_by resolved_at"),
                responses=response_list(r["id"]),
            )
        )

    @route("/incidents", "POST", ALL)
    def report():
        row = add("incidents", dict(incident_data(True), created_by=g.user["id"]))
        g.notice = project(row, summary)
        return ok(g.notice, 201)

    @route("/incidents/<incidentId>", "PATCH", ALL)
    def edit_incident(incidentId):
        r = editable(incidentId)
        return ok(
            project(
                update("incidents", r["id"], incident_data(False)),
                "id title description district danger_level_code status_code updated_at",
            )
        )

    @route("/incidents/<incidentId>", "DELETE", ("USER", "ADMIN"))
    def delete_incident(incidentId):
        r = editable(incidentId)
        heroes = many(
            "SELECT hero_id FROM responses WHERE incident_id=%s AND result='IN_PROGRESS'",
            (r["id"],),
        )
        result = remove("incidents", r["id"])
        for h in heroes:
            release(h["hero_id"])
        return result

    @route("/incidents/<incidentId>/status", "PATCH", STAFF)
    def change_status(incidentId):
        r = item("incidents", incidentId)
        target = choice(body(["status"], ["status"])["status"], moves, "status")
        if target not in moves[r["status_code"]]:
            conflict("INVALID_STATUS_TRANSITION", "Переход запрещён")
        if target in ("HERO_ON_SITE", "RESOLVED") and not one(
            "SELECT 1 FROM responses WHERE incident_id=%s", (r["id"],)
        ):
            conflict("NO_HERO_ASSIGNED", "Назначьте героя")
        result = one(
            "UPDATE incidents SET status_code=%s,resolved_at=CASE WHEN %s THEN now() END WHERE id=%s RETURNING *",
            (target, target == "RESOLVED", r["id"]),
        )
        return ok(project(result, "id status_code resolved_at"))

    def hero_out(r, detail=False, editing=False):
        if not r:
            return {}
        specs = many(
            "SELECT s.id,s.name FROM specializations s JOIN hero_specializations h ON h.specialization_id=s.id WHERE h.hero_id=%s ORDER BY h.position",
            (r["id"],),
        )
        result = dict(project(r, "id name"), specializations=specs)
        if g.user or detail:
            result["isAvailable"] = r["is_available"]
        if editing:
            return result
        stats = one(
            """SELECT count(*) AS closed, count(*) FILTER(WHERE r.result='SUCCESS') AS successes,
          round(100.0*coalesce(sum(d.weight) FILTER(WHERE i.status_code='RESOLVED' AND r.result='SUCCESS'),0)
          /nullif(sum(d.weight),0))::int AS rating
          FROM responses r JOIN incidents i ON i.id=r.incident_id
          JOIN danger_levels d ON d.code=i.danger_level_code
          WHERE r.hero_id=%s AND r.result IN ('SUCCESS','FAILED')""",
            (r["id"],),
        )
        result["rating"] = stats["rating"]
        if detail:
            result.update(
                closedResponses=stats["closed"],
                successfulResponses=stats["successes"],
                createdAt=r["created_at"].isoformat(),
            )
        return result

    @route("/heroes", "GET", "PUBLIC")
    def heroes():
        return ok(
            [hero_out(r) for r in many("SELECT * FROM heroes ORDER BY created_at,id")]
        )

    @route("/heroes/<heroId>", "GET", "PUBLIC")
    def hero(heroId):
        return ok(
            hero_out(one("SELECT * FROM heroes WHERE id=%s", (uid(heroId),)), True)
        )

    def save_hero(key=None):
        d = body(
            ["name", "specializationIds", "isAvailable"],
            [] if key else ["name", "specializationIds"],
        )
        fields = {}
        if "name" in d:
            if g.user["role"] != "ADMIN":
                denied()
            fields["name"] = text(d["name"], "name", 100)
        if "isAvailable" in d:
            fields["is_available"] = boolean(d["isAvailable"], "isAvailable")
        if key:
            r = item("heroes", key)
            if fields:
                r = update("heroes", r["id"], fields)
        else:
            r = add("heroes", fields)
        if "specializationIds" in d:
            ids = d["specializationIds"]
            if (
                not isinstance(ids, list)
                or not ids
                or any(type(i) != int or not 1 <= i <= 2147483647 for i in ids)
                or len(set(ids)) != len(ids)
                or len(many("SELECT id FROM specializations WHERE id=ANY(%s)", (ids,)))
                != len(ids)
            ):
                valid("Нужны разные ID существующих специализаций", "specializationIds")
            g.db.execute(
                "DELETE FROM hero_specializations WHERE hero_id=%s", (r["id"],)
            )
            for pos, sid in enumerate(ids, 1):
                add(
                    "hero_specializations",
                    dict(hero_id=r["id"], specialization_id=sid, position=pos),
                )
            if key and not fields:
                r = update("heroes", r["id"], {"name": r["name"]})
        return ok(hero_out(r, editing=bool(key)), 200 if key else 201)

    @route("/heroes", "POST", ADMIN)
    def new_hero():
        return save_hero()

    @route("/heroes/<heroId>", "PATCH", STAFF)
    def edit_hero(heroId):
        return save_hero(heroId)

    @route("/heroes/<heroId>", "DELETE", ADMIN)
    def delete_hero(heroId):
        r = item("heroes", heroId)
        if one("SELECT 1 FROM responses WHERE hero_id=%s", (r["id"],)):
            conflict("HERO_HAS_RESPONSES", "У героя есть отклики")
        return remove("heroes", r["id"])

    def response_list(key):
        rows = many(
            "SELECT r.*,h.name FROM responses r JOIN heroes h ON h.id=r.hero_id WHERE incident_id=%s ORDER BY assigned_at,id",
            (key,),
        )
        return [
            dict(
                project(r, "id result report assigned_at finished_at"),
                hero={"id": r["hero_id"], "name": r["name"]},
            )
            for r in rows
        ]

    def release(key):
        g.db.execute(
            "UPDATE heroes SET is_available=true WHERE id=%s AND NOT EXISTS (SELECT 1 FROM responses WHERE hero_id=%s AND result='IN_PROGRESS')",
            (key, key),
        )

    def response_row(i, r):
        row = item("responses", r)
        if str(row["incident_id"]) != uid(i):
            missing()
        return row

    base = "/incidents/<incidentId>/responses"

    @route(base, "GET", ALL)
    def responses(incidentId):
        return ok(response_list(item("incidents", incidentId)["id"]))

    @route(base, "POST", STAFF)
    def assign(incidentId):
        d = body(["heroId", "report"], ["heroId"])
        i = item("incidents", incidentId)
        h = item("heroes", d["heroId"])
        if i["status_code"] in ("RESOLVED", "REJECTED"):
            conflict("INCIDENT_CLOSED", "Происшествие закрыто")
        if one(
            "SELECT 1 FROM responses WHERE incident_id=%s AND hero_id=%s",
            (i["id"], h["id"]),
        ):
            conflict("HERO_ALREADY_ASSIGNED", "Герой уже назначен")
        if not h["is_available"]:
            conflict("HERO_UNAVAILABLE", "Герой недоступен")
        r = add(
            "responses",
            dict(
                incident_id=i["id"],
                hero_id=h["id"],
                report=text(d["report"], "report", 2000, 0) if "report" in d else None,
            ),
        )
        update("heroes", h["id"], {"is_available": False})
        return ok(
            dict(
                project(r, "id result report assigned_at finished_at"),
                hero=project(h, "id name"),
            ),
            201,
        )

    @route(base + "/<responseId>", "PATCH", STAFF)
    def finish_response(incidentId, responseId):
        r = response_row(incidentId, responseId)
        d = body(["result", "report"])
        fields = {}
        if "report" in d:
            fields["report"] = text(d["report"], "report", 2000, 0)
        if "result" in d:
            fields["result"] = choice(
                d["result"], ["SUCCESS", "FAILED", "IN_PROGRESS"], "result"
            )
            if d["result"] != r["result"]:
                fields["finished_at"] = (
                    None
                    if d["result"] == "IN_PROGRESS"
                    else one("SELECT now() AS t")["t"]
                )
        new = update("responses", r["id"], fields)
        if new["result"] != r["result"]:
            if new["result"] == "IN_PROGRESS":
                update("heroes", r["hero_id"], {"is_available": False})
            else:
                release(r["hero_id"])
        return ok(project(new, "id result report finished_at"))

    @route(base + "/<responseId>", "DELETE", STAFF)
    def withdraw(incidentId, responseId):
        r = response_row(incidentId, responseId)
        result = remove("responses", r["id"])
        if r["result"] == "IN_PROGRESS":
            release(r["hero_id"])
        return result

    def account(key, role="OPERATOR"):
        r = item("accounts", key)
        if r["role"] != role:
            missing()
        return r

    @route("/users/<userId>", "PATCH", STAFF)
    def rename(userId):
        r = account(userId, "USER")
        return ok(
            project(
                update(
                    "accounts",
                    r["id"],
                    {
                        "full_name": text(
                            body(["fullName"], ["fullName"])["fullName"], "fullName"
                        )
                    },
                ),
                "id email full_name role",
            )
        )

    @route("/operators", "GET", ADMIN)
    def operators():
        return ok(
            [
                project(r, "id email full_name is_blocked created_at")
                for r in many(
                    "SELECT * FROM accounts WHERE role='OPERATOR' ORDER BY created_at,id"
                )
            ]
        )

    @route("/operators/<operatorId>", "GET", ADMIN)
    def operator(operatorId):
        return ok(
            project(
                one(
                    "SELECT * FROM accounts WHERE role='OPERATOR' AND id=%s",
                    (uid(operatorId),),
                ),
                "id email full_name email_confirmed is_blocked created_at",
            )
        )

    def operator_data(create):
        keys = ["email", "password", "fullName"]
        d = body(keys, keys if create else [])
        fields = {}
        if "email" in d:
            fields["email"] = email(d["email"])
        if "fullName" in d:
            fields["full_name"] = text(d["fullName"], "fullName")
        if "password" in d:
            fields["password_hash"] = one(
                "SELECT crypt(encode(digest(%s,'sha256'),'hex'),gen_salt('bf',10)) AS hash",
                (password(d["password"]),),
            )["hash"]
        return fields

    @route("/operators", "POST", ADMIN)
    def new_operator():
        return ok(
            project(
                add(
                    "accounts",
                    dict(operator_data(True), role="OPERATOR", email_confirmed=True),
                ),
                "id email full_name role",
            ),
            201,
        )

    @route("/operators/<operatorId>", "PATCH", ADMIN)
    def edit_operator(operatorId):
        return ok(
            project(
                update("accounts", account(operatorId)["id"], operator_data(False)),
                "id email full_name",
            )
        )

    @route("/operators/<operatorId>/block", "PATCH", ADMIN)
    def block(operatorId):
        flag = boolean(body(["isBlocked"], ["isBlocked"])["isBlocked"], "isBlocked")
        fields = {"is_blocked": flag}
        if flag:
            fields["is_logged_in"] = False
        return ok(
            project(
                update("accounts", account(operatorId)["id"], fields), "id is_blocked"
            )
        )

    @app.get("/swagger/<path:name>")
    def swagger_assets(name):
        from swagger_ui_bundle import swagger_ui_path
        from flask import send_from_directory

        return send_from_directory(swagger_ui_path, name)

    @app.get("/")
    def home():
        return send_file(ROOT / "dashboard.html")

    @app.get("/time")
    def time_page():
        return send_file(ROOT / "index.html")

    @app.post("/api/v1/time-to-words")
    def time_endpoint():
        d = body(("time",), ("time",))
        try:
            result = time_to_words(d["time"])
        except InputError as exc:
            fail(400, exc.code, str(exc), "time")
        print(f"{d['time']} -> {result}", flush=True)
        # Сохранён исходный формат ответа ЛР3.
        return jsonify(time=d["time"], result=result)

    @app.get("/openapi.yaml")
    def spec():
        return send_file(ROOT / "openapi.yaml", mimetype="application/yaml")

    @app.get("/docs")
    def docs():
        return send_file(ROOT / "docs.html")

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    create_app().run(host="127.0.0.1", port=args.port, debug=False)
