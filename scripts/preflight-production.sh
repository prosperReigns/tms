#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
ENV_FILE="${1:-.env.production}"
if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing environment file: $ENV_FILE (copy .env.production.example first)." >&2
  exit 2
fi

python3 - "$ENV_FILE" <<'PY'
import base64, re, sys
from pathlib import Path

values = {}
for raw in Path(sys.argv[1]).read_text().splitlines():
    line = raw.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    key, value = line.split("=", 1)
    values[key.strip()] = value.strip().strip('"').strip("'")

required = ["DOMAIN", "ACME_EMAIL", "POSTGRES_DB", "POSTGRES_USER",
            "POSTGRES_PASSWORD", "INGESTION_KEY", "JWT_SECRET",
            "CAMERA_STREAM_ENCRYPTION_KEY"]
missing = [key for key in required if not values.get(key)]
if missing:
    raise SystemExit("Missing required settings: " + ", ".join(missing))
for key in ["POSTGRES_PASSWORD", "INGESTION_KEY", "JWT_SECRET"]:
    value = values[key]
    if "REPLACE_" in value or len(value) < 32:
        raise SystemExit(f"{key} must be replaced with at least 32 characters")
if len({values["POSTGRES_PASSWORD"], values["INGESTION_KEY"], values["JWT_SECRET"]}) != 3:
    raise SystemExit("POSTGRES_PASSWORD, INGESTION_KEY and JWT_SECRET must all be different")
if not re.fullmatch(r"[A-Za-z0-9_-]+", values["POSTGRES_PASSWORD"]):
    raise SystemExit("POSTGRES_PASSWORD must be URL-safe (use openssl rand -hex 32)")
if values.get("DOMAIN", "").lower() in {"localhost", "example.com", "urbanflow.example.com"} or "." not in values["DOMAIN"]:
    raise SystemExit("DOMAIN must be the real public DNS name pointing to this server")
if values["ACME_EMAIL"].lower().endswith("@example.com"):
    raise SystemExit("ACME_EMAIL must be a real administrative email address")
try:
    encoded = values["CAMERA_STREAM_ENCRYPTION_KEY"].encode()
    key = base64.b64decode(encoded, altchars=b"-_", validate=True)
    if len(key) != 32 or base64.urlsafe_b64encode(key) != encoded:
        raise ValueError("wrong key length or encoding")
except Exception as exc:
    raise SystemExit("CAMERA_STREAM_ENCRYPTION_KEY is not a valid Fernet key") from exc
print("Environment file checks passed.")
PY

docker compose --env-file "$ENV_FILE" -f docker-compose.prod.yml config --quiet
echo "Production Compose configuration is valid."
