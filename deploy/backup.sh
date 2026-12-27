#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
out=${1:?Укажите новый закрытый каталог резервной копии}
mkdir "$out"
docker compose stop web worker
trap 'docker compose start web worker' EXIT
docker compose exec -T db pg_dump -U owner -d fc -Fc >"$out/data.dump"
docker compose run --rm --no-deps -T web tar czf - -C /app/private . >"$out/files.tgz"
docker compose run --rm --no-deps -T web python ../deploy/verify.py >"$out/inventory.json"
(cd "$out" && sha256sum data.dump files.tgz inventory.json > SHA256SUMS)
