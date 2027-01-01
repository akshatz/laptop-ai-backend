# Backups

`devops/backup.sh` saves four databases (the app's `custom_app_data`, authentik's, Open WebUI's and
opencode's) and Open WebUI's files. `devops/backup-restore-test.sh` proves they restore. Both are
plain scripts; a systemd timer runs them daily.

## What is and isn't saved

| Saved | Not saved (keep separately) |
|---|---|
| Everyone's chats, documents list, feedback (`custom_app_data`) | `.env` and `openbao/keys.json`: put both in a password manager. Without the unseal key the OpenBao data is useless. |
| authentik: accounts, TOTP devices, flows | OpenBao's own data volume |
| Open WebUI's database and files | Milvus: rebuilt by re-indexing the documents |

The files hold everyone's chats, so they stay out of git and are owner-readable only.

## Settings (in `.env`, all optional)

| Setting | Meaning |
|---|---|
| `BACKUP_DIR` | Where copies go on the laptop (default `~/laptop-ai-backups`). |
| `BACKUP_KEEP_DAYS` | Delete local copies older than this (default 14). |
| `BACKUP_REMOTE` | An `rsync` destination **off the laptop**: `user@host:dir`, or a folder on an external disk or a synced cloud folder. Empty = no off-laptop copy. |
| `BACKUP_PASSPHRASE_FILE` | A file holding a passphrase. With `BACKUP_REMOTE` set it is required: the copy sent away is one AES-256 encrypted archive, and nothing is sent without it. Keep the passphrase in your password manager, not only on the laptop. |

A backup that only lives on the laptop is lost with the laptop: set `BACKUP_REMOTE`.

## Schedule

The laptop is not on at night, so the timer runs at 20:00 and, if the laptop was off then, a few
minutes after it next starts (`Persistent=true`). Install it as your user (nothing is installed by the repo):

```bash
mkdir -p ~/.config/systemd/user
for f in laptop-backup.service laptop-backup.timer; do
  sed "s|@REPO@|$PWD|g" devops/backup/$f > ~/.config/systemd/user/$f
done
systemctl --user daemon-reload
systemctl --user enable --now laptop-backup.timer
systemctl --user list-timers laptop-backup.timer     # next run
journalctl --user -u laptop-backup.service -e        # what the last run said
```

To change the hour: `systemctl --user edit laptop-backup.timer` and override `OnCalendar=`. The service
runs the restore test right after each backup, so a run that cannot restore shows as failed.

## Restore

Test (safe; loads each dump into a scratch database, counts tables and rows, drops it):

```bash
devops/backup-restore-test.sh                                   # the newest local copies
BACKUP_PASSPHRASE_FILE=<file> devops/backup-restore-test.sh <offsite-….tar.enc>   # the off-laptop copy
```

For real (overwrites that database; stop its users first, e.g. `docker compose stop laptop-backend`):

```bash
docker exec -i laptop-postgres pg_restore -U <POSTGRES_USER> --clean --if-exists -d <database> < <file>.dump
```

To get dumps out of an off-laptop archive:
`openssl enc -d -aes-256-cbc -pbkdf2 -pass file:<passphrase file> -in offsite-….tar.enc | tar -xf -`

Run the restore test after every change to the scripts and now and then on the off-laptop copy: a
backup nobody has restored is a guess.
