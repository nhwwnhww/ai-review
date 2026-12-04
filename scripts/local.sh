#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

compose() { docker compose -f "$ROOT/docker-compose.local.yml" "$@"; }

initialize() {
  python3 - <<'PY'
from pathlib import Path
import secrets
path = Path('backend/src/.env.local')
if not path.exists():
    values = {
        'TZ': 'Australia/Brisbane', 'DEBUG': 'True',
        'SECRET_KEY': secrets.token_urlsafe(48),
        'ALLOWED_HOSTS': 'localhost,127.0.0.1,backend',
        'CORS_ALLOWED_ORIGINS': 'http://localhost:4173,http://127.0.0.1:4173',
        'BYPASS_EXTERNAL_SERVICE': 'True', 'DJANGO_LOG_LEVEL': 'INFO',
        'POSTGRES_HOST': 'postgres_db', 'POSTGRES_USER': 'aireview',
        'POSTGRES_PASSWORD': secrets.token_urlsafe(24), 'POSTGRES_DB': 'aireview_local',
        'CELERY_BROKER_URL': 'redis://redis:6379/0',
        'CELERY_RESULT_BACKEND': 'redis://redis:6379/0',
        'LOCAL_EMAIL_MODE': 'console',
        'REAL_CORPUS_PATH': '/app/backend/src/user-corpus',
        'MOUNT_CORPUS_PATH': '/app/backend/src/user-corpus',
        'OLLAMA_BASE_URL': 'http://host.docker.internal:11434/v1',
        'OLLAMA_MODEL': 'qwen3.5:4b',
        'LOCAL_DEMO_USERNAME': 'localdemo',
        'LOCAL_DEMO_PASSWORD': secrets.token_hex(6),
    }
    with path.open('x') as stream:
        path.chmod(0o600)
        stream.write(''.join(f'{key}={value}\n' for key, value in values.items()))
    print('Created private local development settings.')
for folder in ['backend/src/logs', 'user-corpus']:
    Path(folder).mkdir(parents=True, exist_ok=True)
PY
}

case "${1:-up}" in
  up)
    initialize
    if ! docker info >/dev/null 2>&1; then
      if [[ $(uname -s) == Darwin ]]; then open -a Docker; fi
      echo 'Waiting for Docker Desktop...'
      for _ in $(seq 1 60); do
        docker info >/dev/null 2>&1 && break
        sleep 2
      done
      docker info >/dev/null
    fi
    compose up -d --build --wait --wait-timeout 180
    compose exec -T backend python manage.py seed_local_demo
    for _ in $(seq 1 60); do
      if curl -fsS -o /dev/null http://127.0.0.1:4173; then
        echo 'AiReview is ready: http://localhost:4173'
        echo 'Show your local demo login with: bash scripts/local.sh credentials'
        exit 0
      fi
      sleep 2
    done
    echo 'Frontend did not become ready. Inspect: bash scripts/local.sh logs' >&2
    exit 1
    ;;
  down) compose down ;;
  status) compose ps ;;
  logs) compose logs --tail=100 "${@:2}" ;;
  credentials)
    python3 - <<'PY'
from pathlib import Path
path = Path('backend/src/.env.local')
if not path.exists():
    raise SystemExit('Start the app first: bash scripts/local.sh up')
values = dict(line.split('=', 1) for line in path.read_text().splitlines() if '=' in line and not line.startswith('#'))
print('Username: ' + values['LOCAL_DEMO_USERNAME'])
print('Password: ' + values['LOCAL_DEMO_PASSWORD'])
PY
    ;;
  *) echo 'Usage: bash scripts/local.sh up|down|status|logs [service]|credentials' >&2; exit 2 ;;
esac
