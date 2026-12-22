"""Integration suite. Use a disposable database initialized by sql/init."""

import os
from server import create_app
import psycopg
from uuid import uuid4


def run():
    url = os.environ["DATABASE_URL"]
    with psycopg.connect(url) as conn:
        assert conn.info.dbname.endswith("_test"), (
            "Use a temporary database ending in _test"
        )
    app = create_app({"TESTING": True, "RATE_LIMIT": 200})
    c = app.test_client()
    seen = set()

    def call(method, path, who=None, data=None, status=200, err=None):
        with c:
            r = c.open(
                "/api/v1" + path,
                method=method,
                headers={"X-User-Id": who} if who else {},
                **({"json": data} if data is not None else {}),
            )
            from flask import request

            assert r.status_code == status, (method, path, r.status_code, r.json)
            if err:
                assert r.json["error"]["code"] == err, r.json
                print(status, err)
                return
            seen.add(request.endpoint)
            return r.json["data"]

    G, P, H, D = "GET POST PATCH DELETE".split()
    pw = os.environ["DEMO_PASSWORD"]

    def login(e):
        return call(
            P, "/auth/login", data=dict(email=e + "@gotham.example", password=pw)
        )["id"]

    a = login("admin")
    o = login("operator1")
    u = login("novikova")
    e = "demo" + uuid4().hex + "@example.com"
    call(
        P,
        "/auth/register",
        data=dict(email=e, fullName="Тест", password=pw),
        status=201,
    )
    call(P, "/auth/confirm-email", data=dict(email=e))
    call(P, "/auth/password-reset", data=dict(email=e, newPassword=pw))
    assert call(G, "/account", a)["role"] == "ADMIN"
    call(G, "/operators", u, status=403, err="FORBIDDEN")
    call(G, "/operators", status=401, err="UNAUTHORIZED")
    assert len(call(G, "/incident-statuses")) == 5
    assert [r["weight"] for r in call(G, "/danger-levels")] == [1, 2, 3, 5]
    assert "isAvailable" not in call(G, "/heroes")[0]
    assert call(G, "/heroes/" + str(uuid4())) == {}
    h = call(
        P,
        "/heroes",
        a,
        dict(name="Дозор" + uuid4().hex[:6], specializationIds=[6, 7]),
        201,
    )["id"]
    hp = "/heroes/" + h
    assert call(G, hp)["rating"] is None
    call(H, hp, o, dict(name="Фонарь"), 403, "FORBIDDEN")
    call(H, hp, o, dict(specializationIds=[1, 3]))
    call(H, hp, a, dict(specializationIds=[999]), 400, "VALIDATION_ERROR")
    for level, outcome, expected in [("LOW", "FAILED", 0), ("CRITICAL", "SUCCESS", 83)]:
        key = call(
            P,
            "/incidents",
            u,
            dict(title="Дым", description="Тест", district="Центр", dangerLevel=level),
            201,
        )["id"]
        ip = "/incidents/" + key
        assert call(G, "/incidents?status=NEW&district=Центр")[0]["id"] == key
        call(H, ip, u, dict(title="Пожар"))
        call(
            H,
            ip + "/status",
            o,
            dict(status="RESOLVED"),
            409,
            "INVALID_STATUS_TRANSITION",
        )
        call(H, ip + "/status", o, dict(status="IN_PROGRESS"))
        call(H, ip, u, dict(title="Дым"), 409, "INCIDENT_LOCKED")
        call(H, ip + "/status", o, dict(status="HERO_ON_SITE"), 409, "NO_HERO_ASSIGNED")
        rp = ip + "/responses"
        rid = call(P, rp, o, dict(heroId=h), 201)["id"]
        call(P, rp, o, dict(heroId=h), 409, "HERO_ALREADY_ASSIGNED")
        assert not call(G, hp)["isAvailable"]
        call(D, hp, a, status=409, err="HERO_HAS_RESPONSES")
        assert call(G, ip)["responses"] == call(G, rp, o)
        call(H, ip + "/status", o, dict(status="HERO_ON_SITE"))
        call(H, rp + "/" + rid, o, dict(result=outcome, report="Готово"))
        call(H, ip + "/status", o, dict(status="RESOLVED"))
        profile = call(G, hp)
        assert profile["rating"] == expected and profile["isAvailable"]
        print("Rating", profile["rating"])
        if expected == 0:
            old = ip
    call(D, rp + "/" + rid, o)
    call(D, ip, a)
    call(D, old, a)
    call(D, hp, a)
    call(H, "/users/" + u, o, dict(fullName="Новикова Мария Сергеевна"))
    call(G, "/operators", a)
    op = call(
        P, "/operators", a, dict(email="op" + e, password=pw, fullName="Оператор"), 201
    )
    path = "/operators/" + op["id"]
    call(G, path, a)
    call(H, path, a, dict(fullName="Диспетчер"))
    assert call(H, path + "/block", a, dict(isBlocked=True))["isBlocked"]
    call(P, "/auth/logout", a)
    assert len(seen) == 29, seen
    small = create_app({"RATE_LIMIT": 2}).test_client()
    for i in [200, 200, 429]:
        z = small.get("/api/v1/danger-levels")
        assert z.status_code == i
    print("429", z.json["error"]["code"], "Retry-After", z.headers["Retry-After"])
    print("PASS", len(seen), "operations")


if __name__ == "__main__":
    run()
