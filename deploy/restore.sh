#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
archive=${1:?Укажите путь к доверенной резервной копии}
(cd "$archive" && sha256sum -c SHA256SUMS)
docker compose up -d --wait db
test "$(docker compose exec -T db psql -U owner -d fc -Atc "select count(*) from pg_tables where schemaname='public'")" = 0 || { echo 'База не пустая'; exit 2; }
docker compose run --no-deps -T --rm web python -c "import os;assert not os.listdir('/app/private')"
docker compose exec -T db pg_restore -U owner --no-owner --no-acl --exit-on-error --single-transaction -d fc <"$archive/data.dump"
docker compose run --no-deps -T --rm web tar xzf - -C /app/private <"$archive/files.tgz"
docker compose run --no-deps -T --rm migrate python ../deploy/grants.py
docker compose run --no-deps -T --rm web python ../deploy/verify.py | diff - "$archive/inventory.json"
echo 'Количество записей и содержимое версий совпали'
