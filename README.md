# Amgi Anki sync on a VPS

Anki Desktop and Amgi connect to one HTTPS hostname. A private Telegram command restarts the sync server and checks its health. The collection and processed command IDs live in separate Docker volumes.

## Prepare the VPS

Use Linux with systemd, Docker Engine and Compose v2, OpenSSH, sudo and Vault CLI installed. Commands below assume a root shell, SSH on port 22, /usr/bin/docker and /usr/bin/vault. Clone this repo to /opt/amgi-anki. Keep the checkout, .env and host scripts owned by root and writable only by administrators. The instructions assume unused GID 12001 and container UID 12001.

```sh
cd /opt/amgi-anki
groupadd --system --gid 12001 anki-token
useradd --system --gid anki-token --no-create-home --shell /usr/sbin/nologin anki-vault
useradd --create-home --shell /bin/sh anki-restart
install -d -m 0700 /etc/amgi-anki
install -d -m 0750 -o root -g anki-token /etc/amgi-anki/bot_ssh /etc/anki-vault
echo 'd /run/anki-telegram 0750 anki-vault anki-token -' > /etc/tmpfiles.d/anki-telegram.conf
systemd-tmpfiles --create /etc/tmpfiles.d/anki-telegram.conf
install -m 0755 host/restart-anki /usr/local/sbin/restart-anki
ssh-keygen -q -t ed25519 -N '' -f /etc/amgi-anki/bot_ssh/id_ed25519
chown 12001:12001 /etc/amgi-anki/bot_ssh/id_ed25519
install -d -o root -g root -m 0755 /home/anki-restart/.ssh
{ printf '%s ' 'restrict,command="sudo -n /usr/local/sbin/restart-anki"'; cat /etc/amgi-anki/bot_ssh/id_ed25519.pub; } > /home/anki-restart/.ssh/authorized_keys
chmod 0644 /home/anki-restart/.ssh/authorized_keys
awk '{print "host.docker.internal", $1, $2}' /etc/ssh/ssh_host_ed25519_key.pub > /etc/amgi-anki/bot_ssh/known_hosts
echo 'anki-restart ALL=(root) NOPASSWD: /usr/local/sbin/restart-anki ""' > /etc/sudoers.d/anki-restart
chmod 0440 /etc/sudoers.d/anki-restart
visudo -cf /etc/sudoers.d/anki-restart
```

Allow SSH from the bot's Docker network to the host gateway. Use public-key-only authentication for anki-restart. Put your numeric Telegram user ID in /opt/amgi-anki/.env as TELEGRAM_USER_ID=12345 (replace the example).

## Provision the secrets

Create a named remotely managed Cloudflare Tunnel. Configure a public hostname in your zone with origin `http://anki-sync:1234`. Use Anki account authentication for that hostname so Amgi can sync directly. Save the tunnel token as /etc/amgi-anki/tunnel, owned by root with group 65532 and mode 0440. Write one line containing your chosen Anki username:password to /etc/amgi-anki/anki_user with owner root, group 10001 and mode 0440. Use a protected editor or secret provisioning tool for these files.

On the Vault administration machine, use the existing KV v2 mount named kv and AppRole auth mount named approle. Write the bot token without placing its value in shell history (the example uses Bash).

```bash
read -rs -p 'Telegram token: ' telegram_token
printf %s "$telegram_token" | vault kv put -mount=kv anki/telegram bot_token=-
unset telegram_token
vault policy write anki-telegram host/policy.hcl
vault write auth/approle/role/anki-telegram token_policies=anki-telegram token_ttl=20m token_max_ttl=1h secret_id_num_uses=0 secret_id_ttl=0
```

Securely provision the outputs of `vault read -field=role_id auth/approle/role/anki-telegram/role-id` and `vault write -field=secret_id -f auth/approle/role/anki-telegram/secret-id` into /etc/anki-vault/role_id and /etc/anki-vault/secret_id on the VPS. Use root:anki-token and 0440. The reusable SecretID supports unattended reboots. Rotate it through the same provisioning channel.

Copy host/agent.hcl to /etc/anki-vault/agent.hcl and replace the Vault address. Install your private CA in the VPS trust store if needed. Install host/anki-vault.service into /etc/systemd/system/. Run:

```sh
systemctl daemon-reload
systemctl enable --now docker anki-vault.service
cd /opt/amgi-anki
docker compose up -d --build
docker compose ps
```

Vault Agent writes the Telegram token under /run. Only the bot mounts that directory. For rotation, issue a replacement through BotFather and repeat the KV write. Agent checks every minute and the bot rereads between polling requests. Update other senders using the same token. An active Telegram webhook prevents polling.

## First sync and verification

1. Export a full .colpkg from Desktop with media included. Record the card count. Verify the public hostname responds at /health.
2. Configure Desktop with the new HTTPS base URL and Anki sync credentials. On first sync upload the desktop collection. Wait for media sync to finish before connecting Amgi.
3. Set the same URL and account in Amgi and download the server collection. Check Codility, a media card and a review synced back to Desktop. Keep the export and previous endpoint until verified.
4. Send /restart_anki in your private chat. Expect a healthy reply within roughly a minute. Compare container start times to confirm only anki-sync restarted. Groups and other senders should have no effect.
5. During a maintenance window recreate anki-sync, retaining the collection volume. Confirm cards and media survive. After reboot verify all services return. For recovery from a failed first upload, preserve the desktop export and revert clients to the previous endpoint before further reviews.

Inspect service state with `docker compose ps` and `journalctl -u anki-vault.service`. Avoid `docker compose down -v` on the deployed project because it deletes the collection volume. For a server backup stop anki-sync, snapshot the collection volume, then start it again.

Run local command tests with `python3 -m unittest discover -s bot`.
