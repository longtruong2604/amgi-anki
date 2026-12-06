# Amgi Anki sync on Docker

Run Anki sync, Caddy HTTPS and the Telegram restart bot on a single Ubuntu VPS. Docker volumes hold the collection, media, bot state, and certificates. For Kubernetes deployment, see the [K3s guide](../README.md).

## VPS prerequisites

Use an Ubuntu host with Docker Engine in rootful mode, Compose v2, systemd, curl, and a public IPv4 address. This layout is intended for a small personal collection on a single VM, including Oracle's Always Free AMD Micro. Check memory and available disk after your first full media sync. Reserve host IDs 10000, 10001, and 12001 for this deployment. The file permissions below assume Docker UID and GID mapping is disabled.

Create a DNS A record for the sync hostname, for example anki-oci.awsprep.io.vn. Allow inbound TCP 80 and 443 in the cloud security rules and host firewall. Pin SSH access to your admin source. Caddy uses the public ports for HTTPS and automated certificate issuance. Docker publishes the Anki health port on 127.0.0.1 for the restart helper.

The VM needs outbound HTTPS to Telegram and the configured container registries.

## Local credentials

Store credentials on the VPS in one directory per workload. Compose mounts those directories read-only. Use .env for the hostname and optional image tags.

```sh
sudo install -d -m 0700 -o root -g root /etc/amgi-anki/local
sudo install -d -m 0750 -o root -g 10001 /etc/amgi-anki/local/sync
sudo install -d -m 0750 -o root -g 12001 /etc/amgi-anki/local/bot
sudoedit /etc/amgi-anki/local/sync/anki_user
sudoedit /etc/amgi-anki/local/bot/settings.json
sudo chown root:10001 /etc/amgi-anki/local/sync/anki_user
sudo chown root:12001 /etc/amgi-anki/local/bot/settings.json
sudo chmod 0440 /etc/amgi-anki/local/sync/anki_user /etc/amgi-anki/local/bot/settings.json
```

Put one line of `username:password` in `anki_user`, using a username without a colon. Put the Telegram BotFather token and your personal numeric Telegram ID in `settings.json`.

```json
{
  "token": "REPLACE_WITH_BOT_TOKEN",
  "user_id": 123456789
}
```

## Install and start

From the checkout on the VPS, copy `.env.example` to `.env` and set the public Anki hostname.

```sh
sudo install -D -o root -g root -m 0755 host/restart-anki /usr/local/libexec/amgi-anki/restart-anki
sudo install -m 0644 host/amgi-anki.conf /etc/tmpfiles.d/amgi-anki.conf
sudo install -m 0644 host/amgi-anki-restart.socket host/amgi-anki-restart@.service /etc/systemd/system/
sudo systemd-tmpfiles --create /etc/tmpfiles.d/amgi-anki.conf
sudo systemctl daemon-reload
sudo systemctl enable --now docker.service amgi-anki-restart.socket
sudo docker compose config --quiet
sudo docker compose up -d --build anki-sync caddy
sudo docker compose ps
```

Check `https://YOUR_HOSTNAME/health`. If the current K3s bot uses the same token, stop its polling receiver before starting the Docker receiver. For parallel testing use a separate Telegram bot token in the new deployment.

```sh
sudo docker compose up -d --build telegram-bot
```

Open your bot's private chat, tap Start if needed, and select `/restart_anki`. The bot only acts on the configured user's private messages and uses a persistent record to deduplicate updates. Compose selects `ANKI_RESTART_BACKEND=docker`. A systemd Unix socket launches a root-owned helper that restarts the amgi-anki-sync container and checks its loopback health endpoint. The bot container receives access to the restart socket alone.

## Pull images built on another machine

For GitHub-hosted builds and automatic Oracle deployment, see the [Docker release guide](docker-ci.md).

Set `ANKI_SYNC_IMAGE` and `ANKI_BOT_IMAGE` in `.env` on both machines to the same versioned registry tags. Use the same CPU architecture on both hosts or publish multi-architecture images. Sign in to your registry where needed.

On the build machine:

```sh
docker compose build anki-sync telegram-bot
docker compose push anki-sync telegram-bot
```

On the VPS after setting up its credentials and host helper:

```sh
sudo docker compose pull anki-sync telegram-bot caddy
sudo docker compose up -d --no-build anki-sync caddy
sudo docker compose up -d --no-build telegram-bot
```

Start the last service when you are ready to switch the Telegram receiver. When using Vault mode, pass both Compose files on the VPS.

## Sync your collection

1. Sync both clients to the old server and export a full Desktop collection backup with media.
2. Set the new HTTPS URL in Anki Desktop, sign in with the Vault-backed Anki account, and upload the collection when prompted.
3. After media finishes, set the same URL in Amgi and download the server collection. Verify a deck, a media card, and a review synced back to Desktop.
4. Keep a copy of the backup outside the VPS. Oracle may reclaim idle Always Free instances.

## Operation

- Use `sudo docker compose logs --tail=50 anki-sync telegram-bot` and `sudo journalctl -u 'amgi-anki-restart@*'` to diagnose startup or restarts.
- Rotate credentials in the source you configured. The bot rereads its settings between polls. Restart Anki after changing its password and use the new password on each client. Keep the same username for the existing collection.
- For a consistent server backup, stop anki-sync, back up its collection volume, then start it again. Preserve the named volume when replacing containers.

## Optional Vault mode

The VM needs a private route to Vault and an HTTPS name that matches its certificate. Add `VAULT_ADDR` to `.env` and supply both Compose files when starting or managing Vault mode.

Use the existing KV v2 entry kv/amgi-anki. Set these four fields in the same version:

| Key | Value |
| --- | --- |
| `ANKI_USERNAME` | Anki sync username without a colon |
| `ANKI_PASSWORD` | Anki sync password |
| `BOT_TOKEN` | Telegram bot token |
| `TELEGRAM_USER_ID` | Positive numeric ID of the person allowed to restart Anki |

Vault Agent authenticates as a dedicated AppRole and renders two files. Each container mounts its own file directory read-only. Vault grants read access at the entry level.

From an authenticated Vault admin session, enable AppRole at approle if it is missing. Then, from this checkout:

```sh
vault policy write amgi-anki-docker vault/policy.hcl
vault write auth/approle/role/amgi-anki-docker \
  token_policies=amgi-anki-docker token_ttl=20m token_max_ttl=1h \
  secret_id_num_uses=0 secret_id_ttl=0

vault read -field=role_id auth/approle/role/amgi-anki-docker/role-id
vault write -field=secret_id -f auth/approle/role/amgi-anki-docker/secret-id
```

Securely provision the RoleID and SecretID as `role_id` and `secret_id` in `/etc/amgi-anki/vault` on the VPS. Place the CA bundle for the Vault HTTPS endpoint there as `ca.crt`. Use a root-owned parent directory with mode 0700, a bootstrap directory with mode 0750 and group 10000, and bootstrap files with owner root, group 10000, and mode 0440. To create the directories, run:

```sh
sudo install -d -m 0700 /etc/amgi-anki
sudo install -d -m 0750 -o root -g 10000 /etc/amgi-anki/vault
```

The reusable SecretID supports unattended recovery after a reboot. To rotate it, provision a replacement, restart Vault Agent, confirm it renders files, and revoke the previous SecretID through Vault.

After completing the host setup above, start the Vault Agent, Caddy, and sync server. Start the Telegram receiver when ready to cut over from your old bot.

```sh
sudo docker compose -f compose.yaml -f compose.vault.yaml up -d --build anki-sync caddy
sudo docker compose -f compose.yaml -f compose.vault.yaml up -d --build telegram-bot
```

The Agent renders credentials in /run after each boot. It checks Vault every minute for new values.

Run `python3 -m unittest discover -s bot` and `docker compose config --quiet` to validate changes.
