"""Учебный HTTP-сервер. Запуск: python server.py."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time_words import InputError, time_to_words

CLIENT = Path(__file__).with_name("index.html")
ENDPOINT = "/api/v1/time-to-words"
MAX_BODY = 4096


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def error(self, status, code, message):
        self.reply(status, {"error": {"code": code, "message": message}})

    def do_GET(self):
        if self.path == ENDPOINT:
            self.error(405, "METHOD_NOT_ALLOWED", "Используйте метод POST.")
            return
        if self.path != "/":
            self.error(404, "NOT_FOUND", "Адрес не найден.")
            return
        body = CLIENT.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != ENDPOINT:
            self.error(404, "NOT_FOUND", "Адрес не найден.")
            return
        if self.headers.get_content_type() != "application/json":
            self.error(415, "UNSUPPORTED_MEDIA_TYPE", "Ожидается application/json.")
            return
        length = self.headers.get("Content-Length", "")
        if not length.isascii() or not length.isdecimal():
            self.error(400, "INVALID_LENGTH", "Не задан корректный Content-Length.")
            return
        if len(length) > 6 or int(length) > MAX_BODY:
            self.error(413, "BODY_TOO_LARGE", "Тело запроса превышает 4096 байт.")
            return
        try:
            payload = json.loads(self.rfile.read(int(length)).decode("utf-8"))
        except (ValueError, UnicodeError):
            self.error(400, "INVALID_JSON", "Некорректный JSON.")
            return
        if not isinstance(payload, dict) or "time" not in payload:
            self.error(400, "MISSING_TIME", "Ожидается объект с полем time.")
            return
        try:
            result = time_to_words(payload["time"])
        except InputError as exc:
            self.error(400, exc.code, str(exc))
            return
        print(f"{payload['time']} -> {result}", flush=True)
        self.reply(200, {"time": payload["time"], "result": result})


def main():
    parser = argparse.ArgumentParser(description="Время прописью — вариант 17")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        print(f"Откройте http://{args.host}:{args.port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nСервер остановлен.")


if __name__ == "__main__":
    main()
