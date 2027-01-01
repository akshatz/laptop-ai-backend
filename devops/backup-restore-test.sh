#!/usr/bin/env bash
# Proves the newest backups restore: loads each database dump in BACKUP_DIR (default ~/laptop-ai-backups)
# into a scratch database on postgres-db, counts its tables and rows, then drops the scratch database.
# The real databases are never touched. With an offsite-*.tar.enc, pass its path and
# BACKUP_PASSPHRASE_FILE to check that it decrypts and holds the dumps: backup-restore-test.sh <file>.tar.enc
set -euo pipefail
umask 077

cd "$(dirname "$0")/.."
dir="${BACKUP_DIR:-$HOME/laptop-ai-backups}"
user=$(grep '^POSTGRES_USER=' .env | cut -d= -f2-)
psql() { docker exec -i laptop-postgres psql -U "$user" -v ON_ERROR_STOP=1 "$@"; }
scratch="restore_test_$$"
work=$(mktemp -d)
cleanup() { psql -d postgres -qc "drop database if exists $scratch" >/dev/null 2>&1 || true; rm -rf "$work"; }
trap cleanup EXIT

source_dir="$dir"
if [ "${1:-}" ]; then
  [ -n "${BACKUP_PASSPHRASE_FILE:-}" ] || { echo "Set BACKUP_PASSPHRASE_FILE to decrypt $1." >&2; exit 1; }
  openssl enc -d -aes-256-cbc -pbkdf2 -pass "file:$BACKUP_PASSPHRASE_FILE" -in "$1" | tar -C "$work" -xf -
  source_dir="$work"
fi

status=0
for db in custom_app_data authentik open_webui opencode; do
  dump=$(ls -t "$source_dir/$db"-*.dump 2>/dev/null | head -1 || true)
  if [ -z "$dump" ]; then echo "FAIL $db: no dump found in $source_dir"; status=1; continue; fi
  psql -d postgres -qc "drop database if exists $scratch" >/dev/null
  psql -d postgres -qc "create database $scratch" >/dev/null
  if docker exec -i laptop-postgres pg_restore -U "$user" --no-owner -d "$scratch" < "$dump" 2>"$work/err"; then
    tables=$(psql -d "$scratch" -Atc "select count(*) from information_schema.tables where table_schema='public'")
    rows=$(psql -d "$scratch" -Atc "select coalesce(sum(n_live_tup),0)::bigint from pg_stat_user_tables")
    if [ "$tables" -gt 0 ]; then echo "ok   $db: $tables tables, about $rows rows ($(basename "$dump"))"
    else echo "FAIL $db: restored but empty ($(basename "$dump"))"; status=1; fi
  else
    echo "FAIL $db: pg_restore failed: $(head -2 "$work/err")"; status=1
  fi
done
[ "$status" -eq 0 ] && echo "Restore test passed." || echo "Restore test FAILED." >&2
exit "$status"
