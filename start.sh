#!/bin/sh
set -eu
cd "$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  echo 'Install Docker with Compose, then run ./start.sh again.' >&2
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo 'Start Docker, then run ./start.sh again.' >&2
  exit 1
fi

if [ ! -f .env ]; then
  umask 077
  if command -v openssl >/dev/null 2>&1; then
    replay_token=$(openssl rand -hex 24)
  else
    replay_token=$(docker run --rm python:3.14-slim python -c 'import secrets; print(secrets.token_hex(24))')
  fi
  {
    printf 'REPLAY_JAM_ADMIN_TOKEN=%s\n' "$replay_token"
    printf 'REPLAY_JAM_PORT=8000\nREPLAY_JAM_PUBLIC_URL=http://localhost:8000\nGOOGLE_API_KEY=\n'
  } > .env
  echo 'Created .env with a private dashboard token. Keep this file private.'
fi

docker compose up --build -d --wait --wait-timeout 180
echo ''
echo 'Replay Jam is running. Open the REPLAY_JAM_PUBLIC_URL from .env (default: http://localhost:8000/app).'
echo 'Sign in with REPLAY_JAM_ADMIN_TOKEN from .env. The sample sessions work without a model key.'
if [ -t 1 ]; then
  awk -F= '/^REPLAY_JAM_ADMIN_TOKEN=/{print "Dashboard token: " substr($0,index($0,"=")+1)}' .env
fi
echo 'To analyze your own session, add GOOGLE_API_KEY to .env and run docker compose up -d.'
echo 'Stop with docker compose down. Your recordings stay in the replay-data volume.'
