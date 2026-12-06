# Publish Docker images and deploy to Oracle

GitHub Actions builds linux/amd64 images on pushes to main that change the Anki server or bot. It records both GHCR digests in the run summary. When the Oracle deploy job is enabled, it sends the two digests through a restricted SSH key and Oracle pulls them. App credentials are provisioned on Oracle at runtime.

## Prepare Oracle once

Use the [Docker host setup](docker.md) with local credential files, DNS, the restart socket, and an Anki hostname in .env. Put the checkout at `/opt/amgi-anki` and keep the checkout and .env writable only by administrators. Once the host is ready, start Caddy and sign root in to GHCR. For private packages, use a GitHub classic PAT with `read:packages` and access to both packages when Docker prompts for the password.

```sh
cd /opt/amgi-anki
sudo docker compose up -d caddy
sudo docker login ghcr.io -u YOUR_GITHUB_USERNAME
sudo install -D -o root -g root -m 0755 host/release.py /usr/local/libexec/amgi-anki/release
```

Create the dedicated SSH account and its root-owned key directory:

```sh
sudo useradd --system --home-dir /var/lib/amgi-deploy --shell /bin/sh amgi-deploy
sudo install -d -o root -g root -m 0755 /var/lib/amgi-deploy /var/lib/amgi-deploy/.ssh
sudoedit /var/lib/amgi-deploy/.ssh/authorized_keys
```

Generate a dedicated Ed25519 key pair on your admin machine. In authorized_keys, put the options below before the SSH **public key** on the same line. Set the file owner and group to root and mode to 0644.

```text
restrict,command="/usr/bin/sudo -n -- /usr/local/libexec/amgi-anki/release" ssh-ed25519 PUBLIC_KEY
```

Use `sudo visudo -f /etc/sudoers.d/amgi-anki-ci` to add:

```text
amgi-deploy ALL=(root) NOPASSWD: /usr/local/libexec/amgi-anki/release ""
```

Allow GitHub-hosted runners to reach the Oracle SSH listener. Verify the host key out of band. For example, read the public host key from `/etc/ssh/ssh_host_ed25519_key.pub` on Oracle and put the host name and first two public-key fields on a single known_hosts line.

## Configure GitHub

Create a GitHub Actions environment named `Oracle` and restrict deployment branches to main. Add these values:

| Setting | Type | Value |
| --- | --- | --- |
| `ORACLE_SSH_HOST` | Environment variable | Oracle SSH hostname or IPv4 address |
| `ORACLE_SSH_KEY` | Environment secret | Private key for the dedicated deploy account |
| `ORACLE_KNOWN_HOSTS` | Environment secret | Verified known_hosts line for that host |

If the old Telegram deployment uses the same token, stop that receiver when ready to cut over. Then set the **repository variable** `ORACLE_DEPLOY_ENABLED=true` and run **Docker release** from main. Image publishing can run before the deployment is enabled.

## Verify and operate

- The helper accepts exactly two SHA-256 digests. It pulls both images, updates the sync server and bot, and waits for Compose readiness. It restores the previous pair if startup fails and both prior images are available.
- Check the Actions run, `https://YOUR_ANKI_HOST/health`, and a private `/restart_anki` command before migrating the collection.
- The last successful image references are in `/etc/amgi-anki/ci-images.env`. For manual Compose operations using those images, run `sudo docker compose --env-file .env --env-file /etc/amgi-anki/ci-images.env ps` from the checkout.
- Update the root-owned checkout and reinstall host helpers when changing deployment configuration or helper code. The release workflow rolls out the app images.
