# Amgi Anki sync on K3s

Run this workload on your existing K3s VPS and connect it to your existing Vault. Anki stores its SQLite collection and media on one PVC. Cloudflare Tunnel provides an HTTPS URL. A Telegram DM containing exactly `/restart_anki` replaces the single Anki pod and reports whether its replacement passed the HTTP readiness probe.

## Cluster prerequisites

Use kubectl against the intended K3s cluster. The manifests create the amgi-anki namespace, use the default StorageClass (usually local-path), and assume a single VPS node. Size the 5 GiB collection claim for your media before installing. Local-path storage depends on the node's disk. Back it up separately.

Build the two images for the VPS architecture. For a single node, run the following on that VPS from this checkout with Podman and K3s installed. The imported names match the manifests. For a multi-node cluster, use a registry reachable by each node and override the image names in Kustomize.

```sh
podman build -t localhost/amgi-anki-sync:v1 sync
podman build -t localhost/amgi-anki-bot:v1 bot
podman save localhost/amgi-anki-sync:v1 | sudo k3s ctr images import -
podman save localhost/amgi-anki-bot:v1 | sudo k3s ctr images import -
kubectl apply -f k8s/namespace.yaml
```

## Connect the existing Vault

Vault must be reachable over HTTPS from the bot and tunnel pods. Its Kubernetes auth mount must trust this K3s API and have a working TokenReview identity. Reuse your configured mount. If its name differs from kubernetes, update the mount path in the commands and both Agent configs. For a new mount follow the [Vault Kubernetes auth setup](https://developer.hashicorp.com/vault/docs/auth/kubernetes). Use a dedicated Vault reviewer identity for TokenReview.

Using a Vault administrator session with the kv v2 mount enabled, bind the role to this namespace and service account. The token input example uses Bash.

```bash
vault policy write anki-telegram k8s/telegram-policy.hcl
vault write auth/kubernetes/role/anki-telegram \
  bound_service_account_names=anki-telegram \
  bound_service_account_namespaces=amgi-anki audience=vault \
  token_policies=anki-telegram token_ttl=20m
read -rs -p 'Telegram bot token: ' telegram_token
printf %s "$telegram_token" | vault kv put -mount=kv anki-telegram BOT_TOKEN=-
unset telegram_token
```

The Vault Agent sidecar mounts a projected JWT for audience vault. It renders only the Telegram token into a shared memory volume. The bot sees that volume read-only. For rotation, replace the token through BotFather and repeat the KV write. Agent checks KV every minute and the bot rereads between polling requests. Use one polling receiver per bot and remove a preexisting webhook only if you intend to replace its receiver.

## Configure and install

Create a named Cloudflare Tunnel and set the public hostname's origin to `http://anki-sync.amgi-anki.svc.cluster.local:1234`. Allow native Anki account authentication at the hostname. The sync service has no public Kubernetes port.

Store the Cloudflare connector token in `kv/anki-cloudflare` with the field name `TUNNEL_TOKEN`. Give the tunnel its own Vault policy and Kubernetes role.

```bash
vault policy write anki-cloudflare k8s/cloudflare-policy.hcl
vault write auth/kubernetes/role/anki-cloudflare \
  bound_service_account_names=anki-cloudflare \
  bound_service_account_namespaces=amgi-anki audience=vault \
  token_policies=anki-cloudflare token_ttl=20m
read -rs -p 'Cloudflare connector token: ' tunnel_token
printf '%s' "$tunnel_token" | vault kv put -mount=kv anki-cloudflare TUNNEL_TOKEN=-
unset tunnel_token
```

A Vault Agent init container renders the token into a memory-backed volume before cloudflared starts. To rotate the connector token, update its Vault value and run `kubectl -n amgi-anki rollout restart deployment/cloudflared` so the replacement pod reads the new value.

Prepare a private file containing the Anki account in username:password format. Substitute its path, the CA bundle that verifies your Vault server, its pod-reachable address, and your numeric Telegram user ID below.

```sh
kubectl -n amgi-anki create secret generic anki-account --from-file=anki_user=/secure/anki-account
kubectl -n amgi-anki create configmap vault-ca --from-file=ca.crt=/path/to/vault-ca.pem
kubectl -n amgi-anki create configmap amgi-settings \
  --from-literal=vault-addr=https://vault.example.com:8200 \
  --from-literal=telegram-user-id=12345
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
4. Send /restart_anki in your private chat. The bot checks your numeric ID and command age, and records the update ID on its own PVC before acting. Its RBAC permits get/delete on anki-sync-0 only. The delete includes the original UID, and success requires a new Ready pod. Verify that its UID changes while its claim and media persist. Check an unauthorized or group command has no effect.
5. Rotate a test token through Vault and verify command reception returns. Inspect the sidecar with kubectl -n amgi-anki logs deploy/telegram-bot -c vault-agent. After the next VPS reboot verify sync, the tunnel and bot recover.

For a consistent server backup, temporarily scale the StatefulSet to zero, wait for its pod to terminate, snapshot or copy the entire collection volume, then scale back to one. Keep an off-node copy. Deleting the namespace can delete both claims.

Run the bot tests with `python3 -m unittest discover -s bot` and render manifests with `kubectl kustomize k8s`.
