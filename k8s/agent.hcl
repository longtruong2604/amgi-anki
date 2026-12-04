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
  contents = <<-EOT
    {{ with secret "kv/data/amgi-anki" -}}
    {"token": {{ .Data.data.BOT_TOKEN | toJSON }}, "user_id": {{ .Data.data.TELEGRAM_USER_ID | toJSON }}}
    {{- end }}
  EOT
  destination = "/run/anki-telegram/settings.json"
  perms = "0440"
  backup = false
  error_on_missing_key = true
}
