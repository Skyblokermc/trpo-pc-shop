"""Generate local credentials once. Never commit .env."""

import os, secrets
from pathlib import Path

if not Path(".env").exists():
    with os.fdopen(
        os.open(".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
    ) as stream:
        print("DB_PASSWORD=" + secrets.token_hex(18), file=stream)
        print("DEMO_PASSWORD=City9" + secrets.token_hex(6), file=stream)
print("Local settings: .env")
