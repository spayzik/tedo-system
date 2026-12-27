#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
for exe in docker python3; do
  command -v "$exe" >/dev/null || { echo "Не установлен $exe" >&2; exit 1; }
done
docker info >/dev/null
docker compose version
case "${1:-}" in
  ""|--demo) ;;
  *) echo "Использование: sh install.sh [--demo]" >&2; exit 2 ;;
esac
if [ ! -e .env ]; then
  python3 - <<'PY'
import os,secrets
with open('.env','x') as out:
    for k in ('FC_SECRET','APP_PASSWORD','OWNER_PASSWORD'):
        print(k+'='+secrets.token_urlsafe(52),file=out)
PY
fi
docker compose config --quiet
docker compose build web
docker compose up -d --no-build --wait --wait-timeout 360
docker compose exec -T web python manage.py check
docker compose exec -T web python ../deploy/smoke.py
if [ "${1:-}" = --demo ]; then
  if docker compose exec -T web python manage.py shell -c 'from django.contrib.auth.models import User;import sys;sys.exit(10 if User.objects.exists() else 0)' ; then
    docker compose run --rm --no-deps -T demo
    docker compose run --rm --no-deps -T demo python ../deploy/check_demo.py
  else
    rc=$?
    [ "$rc" -eq 10 ] || exit "$rc"
    echo "Пользователи уже существуют. Данные не изменены."
  fi
fi
docker compose ps
docker compose port web 3100
echo 'Система запущена. Инструкция по входу в README.md.'
