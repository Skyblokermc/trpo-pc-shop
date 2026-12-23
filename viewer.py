"""Public read-only view of the lab's incident summary."""

from functools import lru_cache
from gzip import compress
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from urllib.parse import urlencode

import yaml
from flask import Flask, Response, abort, request, send_from_directory
from swagger_ui_bundle import swagger_ui_path

app = Flask(__name__, static_folder=None)
root = Path(__file__).parent
spec = yaml.safe_load((root / "openapi.yaml").read_text())
operation = spec["paths"]["/incidents"]["get"]
operation["security"] = []
operation["description"] = (
    "Сводка учебных происшествий. Доступны фильтры по статусу, району и уровню опасности."
)
spec["paths"] = {"/incidents": {"get": operation}}
spec["components"].pop("securitySchemes", None)
spec["info"].update(
    title="Готэм. Лабораторная работа № 5",
    description="Занько Арсений, группа 2520. Для проверки откройте GET /incidents, нажмите Try it out и Execute.",
)
public_spec = yaml.safe_dump(spec, allow_unicode=True, sort_keys=False)


@app.before_request
def read_only():
    if request.method not in {"GET", "HEAD"}:
        abort(405)


@app.after_request
def prevent_cache(response):
    if request.endpoint != "asset":
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
def index():
    return send_from_directory(root, "public.html")


@app.get("/docs")
def docs():
    return """<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Готэм. Сводка происшествий</title>
<p style="font:17px system-ui;margin:16px 5%"><a href="/">Быстрая проверка сводки</a>　<a href="/openapi.yaml">Файл OpenAPI</a></p>
<link rel="stylesheet" media="print" onload="this.media='all'" href="/swagger/swagger-ui.css">
<div id="api"></div><script src="/swagger/swagger-ui-bundle.js"></script>
<script>SwaggerUIBundle({url:'/openapi.yaml',dom_id:'#api',validatorUrl:null,
docExpansion:'full',supportedSubmitMethods:['get'],defaultModelsExpandDepth:-1})</script></html>"""


@lru_cache(maxsize=2)
def compressed_asset(name):
    return compress((Path(swagger_ui_path) / name).read_bytes(), compresslevel=6)


@app.get("/swagger/<name>")
def asset(name):
    if name not in {"swagger-ui.css", "swagger-ui-bundle.js"}:
        abort(404)
    if request.accept_encodings["gzip"] > 0:
        mime = "text/css" if name.endswith(".css") else "application/javascript"
        response = Response(compressed_asset(name), mimetype=mime)
        response.headers["Content-Encoding"] = "gzip"
    else:
        response = send_from_directory(swagger_ui_path, name)
    response.headers["Vary"] = "Accept-Encoding"
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


@app.get("/openapi.yaml")
def schema():
    return Response(public_spec, mimetype="application/yaml")


@app.get("/api/v1/incidents")
def summary():
    if set(request.args) - {"status", "district", "dangerLevel"}:
        abort(400)
    query = urlencode(request.args.to_dict())
    client = HTTPConnection("api", 8000, timeout=4)
    try:
        client.request("GET", "/api/v1/incidents?" + query)
        upstream = client.getresponse()
        if upstream.status not in {200, 400, 429}:
            abort(502)
        result = Response(
            upstream.read(), status=upstream.status, mimetype="application/json"
        )
        if upstream.status == 429:
            result.headers["Retry-After"] = upstream.getheader("Retry-After", "60")
        return result
    except (OSError, HTTPException):
        abort(503)
    finally:
        client.close()
