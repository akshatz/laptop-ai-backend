#!/usr/bin/env bash
# Backs up the databases (the app's, authentik's, Open WebUI's, opencode's) and Open WebUI's files to
# BACKUP_DIR (default ~/laptop-ai-backups, outside the repo: they hold everyone's chats, so never commit
# them). postgres-db must be running; for a consistent copy of Open WebUI's files, stop open-webui first.
#
# Optional, all read from the environment or .env:
#   BACKUP_KEEP_DAYS        delete local copies older than this (default 14)
#   BACKUP_REMOTE           an rsync destination off the laptop (user@host:dir, or another disk's folder)
#   BACKUP_PASSPHRASE_FILE  a file holding a passphrase; with it the copy sent to BACKUP_REMOTE is
#                           encrypted (AES-256). Without it nothing is sent: the files hold everyone's chats.
# Not included: .env and OpenBao (keep their own copies: openbao/keys.json + .env, in a password manager),
# Milvus (rebuilt from the documents).
set -euo pipefail
umask 077

cd "$(dirname "$0")/.."
setting() { local v="${!1:-}"; [ -n "$v" ] || v=$(grep "^$1=" .env 2>/dev/null | cut -d= -f2- || true); echo "$v"; }

dir="$(setting BACKUP_DIR)"; dir="${dir:-$HOME/laptop-ai-backups}"
keep="$(setting BACKUP_KEEP_DAYS)"; keep="${keep:-14}"
remote="$(setting BACKUP_REMOTE)"
passfile="$(setting BACKUP_PASSPHRASE_FILE)"
stamp=$(date +%Y%m%d-%H%M)
user=$(grep '^POSTGRES_USER=' .env | cut -d= -f2-)
image=$(docker inspect --format '{{.Config.Image}}' laptop-postgres)
mkdir -p "$dir"

for db in custom_app_data authentik open_webui opencode; do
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

# Off the laptop: one encrypted archive per run.
if [ -n "$remote" ]; then
  if [ -z "$passfile" ] || [ ! -s "$passfile" ]; then
    echo "BACKUP_REMOTE is set but BACKUP_PASSPHRASE_FILE is missing or empty: not sending unencrypted copies." >&2
    exit 1
  fi
  bundle="$dir/offsite-$stamp.tar.enc"
  tar -C "$dir" -cf - $(cd "$dir" && ls *"$stamp"*.dump *"$stamp"*.tar.gz) \
    | openssl enc -aes-256-cbc -pbkdf2 -salt -pass "file:$passfile" > "$bundle.part"
  mv "$bundle.part" "$bundle"
  rsync -q "$bundle" "$remote"/
  echo "Sent $(basename "$bundle") to $remote"
fi

# Retention: local copies only; the remote keeps what you keep there.
find "$dir" -maxdepth 1 -type f \( -name '*.dump' -o -name '*.tar.gz' -o -name '*.tar.enc' \) -mtime +"$keep" -delete
