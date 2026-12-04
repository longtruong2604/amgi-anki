auto_auth {
  method "kubernetes" {
    mount_path = "auth/kubernetes"
    config = {
      role = "anki-telegram"
      token_path = "/vault-auth/token"
    }
  }
}
template_config {
  static_secret_render_interval = "1m"
}
template {
  contents = "{{ with secret \"kv/data/anki-sync-server\" }}{{ .Data.data.bot_token }}{{ end }}"
  destination = "/run/anki-telegram/bot_token"
  perms = "0440"
  backup = false
  error_on_missing_key = true
}
