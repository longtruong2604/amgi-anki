# Amgi Anki sync on K3s

Run this workload on your existing K3s VPS and connect it to your existing Vault. Anki stores its SQLite collection and media on one PVC. Cloudflare Tunnel provides an HTTPS URL. A Telegram DM containing exactly `/restart_anki` replaces the single Anki pod and reports whether its replacement passed the HTTP readiness probe.

For a small VPS with Docker Engine, see the [Docker Compose setup](docs/docker.md). Compose supports local credential files and an optional Vault Agent. It uses Caddy for HTTPS and a host helper for the Telegram restart command.

## Cluster prerequisites

Use kubectl against the intended K3s cluster. The manifests create the amgi-anki namespace, use the default StorageClass (usually local-path), and assume a single VPS node. Size the 5 GiB collection claim for your media before installing. Local-path storage depends on the node's disk. Back it up separately.

Build the two images for the VPS architecture. The example uses Docker on a single K3s node. The imported names match the manifests. For a multi-node cluster, use a registry reachable by each node and override the image names in Kustomize.

```sh
docker build -t localhost/amgi-anki-sync:v1 sync
docker build -t localhost/amgi-anki-bot:v3 bot
docker save localhost/amgi-anki-sync:v1 | sudo k3s ctr -n k8s.io images import -
docker save localhost/amgi-anki-bot:v3 | sudo k3s ctr -n k8s.io images import -
kubectl apply -f k8s/namespace.yaml
```

## Connect the existing Vault

Vault must be reachable over HTTPS from the Anki, bot, and tunnel pods. Its Kubernetes auth mount must trust this K3s API and have a working TokenReview identity. Reuse your configured mount. If its name differs from kubernetes, update the mount path in the commands and Agent configs. For a new mount follow the [Vault Kubernetes auth setup](https://developer.hashicorp.com/vault/docs/auth/kubernetes). Use a dedicated Vault reviewer identity for TokenReview.

In the Vault UI, create or edit `amgi-anki` in the `kv` v2 mount and save these fields in one version.

| Field | Value |
| --- | --- |
| `BOT_TOKEN` | Telegram bot token |
| `TELEGRAM_USER_ID` | Positive numeric user ID allowed to restart Anki |
| `TUNNEL_TOKEN` | Cloudflare connector token |
| `ANKI_USERNAME` | Sync account username without a colon |
| `ANKI_PASSWORD` | Sync account password |

Vault authorizes reads at the secret path, so all three workload identities can read the entry. Each Agent renders the fields its container needs.

From an authenticated Vault administrator session, create or update the ACL policies and bind each role to its service account.

```bash
vault policy write anki-telegram k8s/telegram-policy.hcl
vault write auth/kubernetes/role/anki-telegram \
  bound_service_account_names=anki-telegram \
  bound_service_account_namespaces=amgi-anki audience=vault \
  token_policies=anki-telegram token_ttl=20m
vault policy write anki-cloudflare k8s/cloudflare-policy.hcl
vault write auth/kubernetes/role/anki-cloudflare \
  bound_service_account_names=anki-cloudflare \
  bound_service_account_namespaces=amgi-anki audience=vault \
  token_policies=anki-cloudflare token_ttl=20m
vault policy write anki-sync k8s/sync-policy.hcl
vault write auth/kubernetes/role/anki-sync \
  bound_service_account_names=anki-sync \
  bound_service_account_namespaces=amgi-anki audience=vault \
  token_policies=anki-sync token_ttl=20m
```

Edit individual fields in Vault while keeping the rest of the entry. The bot's Agent checks KV every minute and the bot rereads its settings between polling requests. Use one polling receiver per bot. The tunnel and sync Agents read KV at pod startup. After rotating `TUNNEL_TOKEN`, run `kubectl -n amgi-anki rollout restart deployment/cloudflared`. After rotating `ANKI_PASSWORD`, restart `statefulset/anki-sync` and use the new password on each client.

## Configure and install

Create a named Cloudflare Tunnel and set the public hostname's origin to `http://anki-sync.amgi-anki.svc.cluster.local:1234`. Allow native Anki account authentication at the hostname. The sync service has no public Kubernetes port.

Supply the CA bundle that verifies your Vault server and the HTTPS address reachable from the pods.

```sh
kubectl -n amgi-anki create configmap vault-ca --from-file=ca.crt=/path/to/vault-ca.pem
kubectl -n amgi-anki create configmap amgi-settings \
  --from-literal=vault-addr=https://vault.example.com:8200
kubectl apply --dry-run=server -k k8s
kubectl apply -k k8s
kubectl -n amgi-anki rollout status statefulset/anki-sync
kubectl -n amgi-anki get pods,pvc
```

For an upgrade, build/import uniquely tagged images and update the manifest references. Preserve the namespace and PVCs. Vault or Telegram downtime affects command reception independently of sync.

## First sync and verification

1. Export your full Anki Desktop collection as a .colpkg including media. Record the card count and keep the old endpoint available.
2. Confirm the public HTTPS /health endpoint responds. Configure Desktop with the HTTPS base URL and Anki account. Upload the desktop collection to the empty server and wait for media sync.
3. Point Amgi to the same URL and download the collection. Check Codility, media, and a review synced back to Desktop before retiring the old endpoint.
4. Open the bot's private chat and tap Start if this is your first message. The bot registers /restart_anki in the command menu for the configured Telegram user. Send the command and check the reply. The bot checks your numeric ID and command age, and records the update ID on its own PVC before acting. Its RBAC permits get/delete on anki-sync-0 only. The delete includes the original UID, and success requires a new Ready pod. Verify that its UID changes while its claim and media persist. Check an unauthorized or group command has no effect.
5. Rotate a test token through Vault and verify command reception returns. Inspect the sidecar with kubectl -n amgi-anki logs deploy/telegram-bot -c vault-agent. After the next VPS reboot verify sync, the tunnel and bot recover.

For a consistent server backup, temporarily scale the StatefulSet to zero, wait for its pod to terminate, snapshot or copy the entire collection volume, then scale back to one. Keep an off-node copy. Deleting the namespace can delete both claims.

Run the bot tests with `python3 -m unittest discover -s bot` and render manifests with `kubectl kustomize k8s`.
