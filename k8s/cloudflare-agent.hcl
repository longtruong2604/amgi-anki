exit_after_auth = true

auto_auth {
  method "kubernetes" {
    mount_path = "auth/kubernetes"
    config = {
      role = "anki-cloudflare"
      token_path = "/vault-auth/token"
    }
  }
}

template {
  contents = "{{ with secret \"kv/data/anki-cloudflare\" }}{{ .Data.data.TUNNEL_TOKEN }}{{ end }}"
  destination = "/secret/token"
  perms = "0400"
  backup = false
  error_on_missing_key = true
}
