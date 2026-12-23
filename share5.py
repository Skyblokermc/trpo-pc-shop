"""Временный доступ к сводке. Запускается вручную, завершается по Ctrl+C."""

import re
import subprocess
import sys
from urllib.request import urlopen


def main():
    with urlopen("http://127.0.0.1:8058/openapi.yaml", timeout=5) as response:
        spec = response.read()
        if b"/incidents:" not in spec or b"/auth/" in spec or b"post:" in spec:
            sys.exit("Проверьте, какой сервис работает на порту 8058.")
    command = [
        "ssh",
        "-F",
        "/dev/null",
        "-T",
        "-o",
        "IdentityAgent=none",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "IdentityFile=none",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=18",
        "-o",
        "ServerAliveInterval=30",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "UserKnownHostsFile=.lab5-hosts",
        "-o",
        "StrictHostKeyChecking=accept-new",
        "-R",
        "80:127.0.0.1:8058",
        "nokey@localhost.run",
    ]
    print("Открываю доступ к учебной сводке через localhost.run…", flush=True)
    with subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    ) as tunnel:
        try:
            for line in tunnel.stdout:
                match = re.search(r"https://[a-z0-9.-]+\.lhr\.life\b", line)
                if match and "tunneled" in line:
                    link = match.group()
                    print(
                        f"Проверка  {link}/\nSwagger   {link}/docs\nСводка    {link}/api/v1/incidents",
                        flush=True,
                    )
                    print(
                        "Оставьте это окно открытым на время показа. Ctrl+C закроет доступ.",
                        flush=True,
                    )
                elif line.startswith("ssh:") or "forwarding failed" in line.lower():
                    print(line.rstrip(), flush=True)
        except KeyboardInterrupt:
            pass
        finally:
            if tunnel.poll() is None:
                tunnel.terminate()
            print("Сеанс завершён. Для новой ссылки снова запустите share5.py.")


if __name__ == "__main__":
    main()
