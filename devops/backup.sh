#!/usr/bin/env bash
# Backs up laptop-backend's and Open WebUI's databases and Open WebUI's files to BACKUP_DIR
# (default ~/laptop-ai-backups, outside the repo: they hold everyone's chats, so never commit them).
# postgres-db must be running; for a consistent copy of the files, stop open-webui first.
# Not included: .env, OpenBao, authentik's database, Milvus (rebuilt from the documents).
set -euo pipefail
umask 077

cd "$(dirname "$0")/.."
dir="${BACKUP_DIR:-$HOME/laptop-ai-backups}"
stamp=$(date +%Y%m%d-%H%M)
user=$(grep '^POSTGRES_USER=' .env | cut -d= -f2-)
image=$(docker inspect --format '{{.Config.Image}}' laptop-postgres)
mkdir -p "$dir"

for db in custom_app_data open_webui; do
  docker exec laptop-postgres pg_dump -U "$user" -Fc "$db" > "$dir/$db-$stamp.dump.part"
  mv "$dir/$db-$stamp.dump.part" "$dir/$db-$stamp.dump"
done

# cache/ holds downloaded models, which come back by themselves.
files="$dir/open-webui-data-$stamp.tar.gz"
docker run --rm -v laptop-ai-backend_open-webui-data:/d:ro "$image" \
  tar -C /d --exclude=./cache -czf - . > "$files.part"
gzip -t "$files.part"
mv "$files.part" "$files"

ls -lh "$dir"/*"$stamp"*
