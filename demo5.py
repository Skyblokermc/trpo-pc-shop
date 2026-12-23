"""ЛР5. Проверка REST API и письма в локальном Mailpit на отдельной заявке."""

import json
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import UUID

API = "http://127.0.0.1:8056/api/v1"
MAIL = "http://127.0.0.1:8057/api/v1/messages"
STATE = Path(".demo5-id")


def call(method, path, body=None, user=None, quiet=False):
    headers = {"Content-Type": "application/json"}
    if user:
        headers["X-User-Id"] = user
    data = json.dumps(body).encode() if body else None
    with urlopen(
        Request(API + path, data, headers, method=method), timeout=10
    ) as response:
        result = json.load(response)["data"]
        if not quiet:
            print(method, path, " -> HTTP", response.status)
        return result


def display(row):
    print(row["title"], "/", row["district"], "/", row["status"])


def check_mail(key):
    for _ in range(12):
        with urlopen(MAIL, timeout=4) as response:
            messages = json.load(response)["messages"]
        for message in messages:
            if key in message["Subject"]:
                print("Mailpit  GET /api/v1/messages  -> HTTP 200")
                print("Получатель", message["To"][0]["Address"])
                print("Тема", message["Subject"])
                return
        time.sleep(0.5)
    raise RuntimeError("Уведомление с номером заявки не найдено")


def main(action):
    if action == "count":
        print("Происшествий в сводке", len(call("GET", "/incidents")))
        return
    if action == "create":
        if STATE.exists():
            sys.exit(
                "Есть тестовая заявка. Проверьте её командой python3 demo5.py read."
            )
    else:
        if not STATE.exists():
            sys.exit("Сначала выполните python3 demo5.py create")
        key = str(UUID(STATE.read_text().strip()))
        path = "/incidents/" + key
        if action == "mail":
            return check_mail(key)
        if action == "read":
            row = call("GET", path)
            if row.get("id") != key:
                sys.exit("Заявка не найдена")
            return display(row)
    password = next(
        line.partition("=")[2]
        for line in Path(".env").read_text().splitlines()
        if line.startswith("DEMO_PASSWORD=")
    )
    user = call(
        "POST",
        "/auth/login",
        {"email": "novikova@gotham.example", "password": password},
        quiet=True,
    )["id"]
    try:
        if action == "create":
            row = call(
                "POST",
                "/incidents",
                {
                    "title": "Учебная тревога ЛР5",
                    "description": "Проверка сохранности данных в Docker",
                    "district": "Центр",
                    "dangerLevel": "HIGH",
                },
                user,
            )
            STATE.write_text(row["id"])
            print("ID", row["id"])
            display(row)
        else:
            row = call("GET", path, user=user, quiet=True)
            if not row:
                STATE.unlink()
                sys.exit("Тестовая запись отсутствует. Запустите create.")
            if row["title"] != "Учебная тревога ЛР5" or row["createdBy"] != user:
                sys.exit("Выбрана чужая запись, операция остановлена")
            if action == "update":
                changed = call("PATCH", path, {"district": "Порт"}, user)
                display(changed)
            elif action == "delete":
                print(call("DELETE", path, user=user))
                if call("GET", path, quiet=True):
                    sys.exit("Запись всё ещё есть в базе")
                STATE.unlink()
                print("Происшествий в сводке", len(call("GET", "/incidents")))
    finally:
        call("POST", "/auth/logout", user=user, quiet=True)


if __name__ == "__main__":
    options = ["count", "create", "mail", "read", "update", "delete"]
    if len(sys.argv) != 2 or sys.argv[1] not in options:
        sys.exit("python3 demo5.py " + " | ".join(options))
    main(sys.argv[1])
