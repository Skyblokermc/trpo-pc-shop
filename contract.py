"""Generate OpenAPI 3.0 from the actual Flask routes and their contracts."""

import re
from pathlib import Path
import yaml
from server import create_app

app = create_app()
spec = {
    "openapi": "3.0.3",
    "info": {
        "title": "Готэм • Происшествия и герои",
        "description": "Учебный API. Выполните вход и вставьте data.id в Authorize (X-User-Id). Для входа в другую роль очистите Authorize. Лимит по умолчанию 60 запросов в минуту.",
        "version": "1.0.0",
    },
    "servers": [{"url": "/api/v1"}],
    "paths": {},
    "components": {
        "securitySchemes": {
            "Session": {
                "type": "apiKey",
                "name": "X-User-Id",
                "in": "header",
                "description": "UUID активной учётной записи, полученный при входе",
            }
        }
    },
}
contracts = """Регистрация|email password fullName|accountId email|EMAIL_ALREADY_EXISTS
Подтверждение почты|email|emailConfirmed|ACCOUNT_NOT_FOUND EMAIL_ALREADY_CONFIRMED
Вход|email password|id email fullName role|INVALID_CREDENTIALS EMAIL_NOT_CONFIRMED ACCOUNT_BLOCKED
Смена пароля без кода|email newPassword|passwordChanged|ACCOUNT_NOT_FOUND EMAIL_NOT_CONFIRMED
Мой профиль||id email fullName role emailConfirmed
Выход||loggedOut
Статусы происшествий||*code title sortOrder
Уровни опасности||*code title sortOrder weight
Сводка происшествий от новых к старым||*id title district dangerLevel status createdAt
Карточка происшествия||id title description district dangerLevel status createdAt createdBy resolvedAt responses
Сообщить о происшествии|title description district dangerLevel|id title district dangerLevel status createdAt
Изменить заявку (житель — только свою новую)|title? description? district? dangerLevel?|id title description district dangerLevel status updatedAt|INCIDENT_LOCKED
Удалить заявку с откликами (житель — только свою новую)||deleted|INCIDENT_LOCKED
Перевести заявку на следующий этап|status|id status resolvedAt|INVALID_STATUS_TRANSITION NO_HERO_ASSIGNED
Герои и рейтинг||*id name specializations rating isAvailable?
Профиль героя||id name specializations rating isAvailable closedResponses successfulResponses createdAt
Создать героя|name specializationIds isAvailable?|id name specializations isAvailable rating|HERO_ALREADY_EXISTS
Изменить героя (имя меняет только администратор)|name? specializationIds? isAvailable?|id name specializations isAvailable|HERO_ALREADY_EXISTS
Удалить героя без откликов||deleted|HERO_HAS_RESPONSES
Назначения на происшествие||*id hero result report assignedAt finishedAt
Назначить свободного героя|heroId report?|id hero result report assignedAt finishedAt|INCIDENT_CLOSED HERO_UNAVAILABLE HERO_ALREADY_ASSIGNED
Обновить результат или отчёт|result? report?|id result report finishedAt
Снять назначение||deleted
Изменить ФИО жителя|fullName|id email fullName role
Список операторов||*id email fullName isBlocked createdAt
Профиль оператора||id email fullName isBlocked emailConfirmed createdAt
Создать оператора с подтверждённой почтой|email password fullName|id email fullName role|EMAIL_ALREADY_EXISTS
Изменить оператора|email? password? fullName?|id email fullName|EMAIL_ALREADY_EXISTS
Блокировка или разблокировка|isBlocked|id isBlocked
Время прописью (ЛР3)|time|time result""".splitlines()
labels = dict(
    zip(
        "id email password fullName accountId emailConfirmed role newPassword passwordChanged loggedOut code title sortOrder weight district dangerLevel status createdAt createdBy resolvedAt responses description updatedAt deleted name specializations rating isAvailable closedResponses successfulResponses specializationIds hero result report assignedAt finishedAt heroId isBlocked time incidentId operatorId userId responseId".split(),
        "Идентификатор записи|Электронная почта|Пароль с буквой и цифрой|ФИО|UUID нового пользователя|Почта подтверждена|Роль учётной записи|Новый пароль с буквой и цифрой|Пароль изменён|Выход выполнен|Код справочника|Название|Порядок показа|Вес опасности 1, 2, 3 или 5|Район города|Уровень опасности|Этап обработки|Дата создания|UUID автора|Момент устранения|Отклики на происшествие|Описание происшествия|Время изменения|Удаление выполнено|Псевдоним или специализация|Специализации по порядку|Взвешенный процент успеха от 0 до 100, null без закрытых откликов|Доступность, в списке только после входа|Завершённые отклики|Успешные отклики|Уникальные номера специализаций по порядку|Назначенный герой|Итог работы|Комментарий диспетчера|Дата назначения|Дата завершения отклика|UUID героя|Блокировка оператора|Время ЧЧ.ММ.СС|UUID происшествия|UUID оператора|UUID жителя|UUID отклика".split(
            "|"
        ),
    )
)


def array(obj):
    return dict(type="array", items=obj)


def schema(keys, inp=False):
    props = {}
    required = []
    for field in keys.split():
        k = field.rstrip("?")
        if k == field:
            required.append(k)
        v = {"type": "string", "description": labels[k]}
        if k == "id" or k.endswith("Id") or k == "createdBy":
            v["format"] = "uuid"
        if k.endswith("At"):
            v["format"] = "date-time"
        if (
            k
            in "emailConfirmed isAvailable passwordChanged loggedOut deleted isBlocked".split()
        ):
            v["type"] = "boolean"
        if k in "rating weight sortOrder closedResponses successfulResponses".split():
            v["type"] = "integer"
        if k in ["resolvedAt", "finishedAt", "rating", "report"] and not inp:
            v["nullable"] = True
        if k == "email":
            v.update(format="email", maxLength=320)
        if k in ["password", "newPassword"]:
            v.update(format="password", minLength=8, maxLength=128)
        if k == "result":
            v["enum"] = ["IN_PROGRESS", "SUCCESS", "FAILED"]
        if k == "status":
            v["enum"] = ["NEW", "IN_PROGRESS", "HERO_ON_SITE", "RESOLVED", "REJECTED"]
        if k == "dangerLevel":
            v["enum"] = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
        if k == "specializationIds":
            v.update(
                array({"type": "integer", "minimum": 1}),
                uniqueItems=True,
                minItems=1,
                example=[6, 7],
            )
        if k == "hero":
            v.update(schema("id name"))
        if k == "responses":
            v.update(array(schema("id hero result report assignedAt finishedAt")))
        if k == "specializations":
            ob = schema("id name")
            ob["properties"]["id"] = {
                "type": "integer",
                "description": "Код специализации",
            }
            v.update(array(ob))
        if k == "time":
            v.update(
                example="12.01.20",
                pattern=r"^([01][0-9]|2[0-3])\.[0-5][0-9]\.[0-5][0-9]$",
            )
        limits = dict(
            fullName=200,
            title=200,
            district=100,
            name=100,
            description=5000,
            report=2000,
        )
        if k in limits:
            v.update(minLength=0 if k == "report" else 1, maxLength=limits[k])
        props[k] = v
    ob = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        ob["required"] = required
    elif inp:
        ob["minProperties"] = 1
    return ob


def content(obj):
    return {"application/json": {"schema": obj}}


def wrap(k, v):
    return {"type": "object", "required": [k], "properties": {k: v}}


err = wrap(
    "error",
    {
        "type": "object",
        "required": ["code", "message", "details"],
        "properties": {
            "code": {"type": "string", "description": "Машинный код"},
            "message": {"type": "string", "description": "Описание ошибки"},
            "details": array(
                {
                    "type": "object",
                    "properties": {
                        "field": {"type": "string", "description": "Ошибочное поле"},
                        "message": {"type": "string", "description": "Причина"},
                    },
                }
            ),
        },
    },
)
spec["components"]["schemas"] = {"Error": err}
rules = [r for r in app.url_map.iter_rules() if r.rule.startswith("/api/v1/")]
for n, (r, line) in enumerate(zip(rules, contracts, strict=True), 1):
    path = r.rule[7:].replace("<", "{").replace(">", "}")
    method = next(iter(r.methods - {"OPTIONS", "HEAD"})).lower()
    title, fields, result, extra = (line + "|").split("|")[:4]
    role = getattr(app.view_functions[r.endpoint], "roles", "PUBLIC")
    secured = type(role) == tuple
    tag = next(
        v
        for last, v in [
            (6, "Вход и профиль"),
            (14, "Происшествия"),
            (19, "Герои"),
            (23, "Отклики"),
            (29, "Управление"),
            (30, "ЛР3"),
        ]
        if n <= last
    )
    op = dict(
        summary=title,
        operationId=r.endpoint,
        tags=[tag],
        parameters=[],
        security=[{"Session": []}]
        if secured
        else ([{}, {"Session": []}] if role == "PUBLIC" and n != 30 else []),
        description="Доступ — "
        + (", ".join(role) if secured else "все роли" if role == "PUBLIC" else "гость")
        + ".",
    )
    for k in sorted(r.arguments):
        op["parameters"].append(
            {
                "in": "path",
                "name": k,
                "description": labels[k],
                "schema": {"type": "string", "format": "uuid"},
                "required": True,
            }
        )
    if n == 9:
        for k, v in schema("status district dangerLevel")["properties"].items():
            op["parameters"].append(
                {"in": "query", "name": k, "description": labels[k], "schema": v}
            )
    if fields:
        op["requestBody"] = {"required": True, "content": content(schema(fields, True))}
    obj = schema(result.lstrip("*"))
    if result.startswith("*"):
        obj = array(obj)
    if n in [10, 16, 26]:
        obj = {
            "oneOf": [
                obj,
                {
                    "type": "object",
                    "maxProperties": 0,
                    "description": "Запись отсутствует",
                },
            ]
        }
    if n == 30:
        obj["properties"]["result"] = {
            "type": "string",
            "description": "Время прописью",
        }
    resp = {
        "201" if n in (1, 11, 17, 21, 27) else "200": {
            "description": "Успешное выполнение",
            "content": content(obj if n == 30 else wrap("data", obj)),
        }
    }
    codes = {
        400: ["VALIDATION_ERROR"],
        429: ["TOO_MANY_REQUESTS"],
        500: ["INTERNAL_ERROR"],
    }
    if n != 30:
        codes.update(
            {
                401: ["UNAUTHORIZED"],
                403: ["ACCOUNT_BLOCKED"]
                + (
                    ["FORBIDDEN"]
                    if secured
                    else ["ALREADY_AUTHENTICATED"]
                    if role == "GUEST"
                    else []
                ),
            }
        )
    else:
        codes[400].extend(["INVALID_TYPE", "INVALID_FORMAT", "OUT_OF_RANGE"])
    if fields:
        codes.update({413: ["BODY_TOO_LARGE"], 415: ["UNSUPPORTED_MEDIA_TYPE"]})
    if (r.arguments and n not in [10, 16, 26]) or n == 21:
        codes[404] = ["NOT_FOUND"]
    for e in extra.split():
        group = codes.setdefault(
            {
                "INVALID_CREDENTIALS": 401,
                "EMAIL_NOT_CONFIRMED": 403,
                "ACCOUNT_BLOCKED": 403,
                "ACCOUNT_NOT_FOUND": 404,
            }.get(e, 409),
            [],
        )
        if e not in group:
            group.append(e)
    for status, items in codes.items():
        resp[str(status)] = {
            "description": ", ".join(items),
            "content": content({"$ref": "#/components/schemas/Error"}),
        }
    resp["429"]["headers"] = {
        "Retry-After": {
            "description": "Секунд до повтора",
            "schema": {"type": "integer"},
        }
    }
    op["responses"] = resp
    spec["paths"].setdefault(path, {})[method] = op
Path("openapi.yaml").write_text(
    yaml.safe_dump(spec, allow_unicode=True, sort_keys=False)
)
