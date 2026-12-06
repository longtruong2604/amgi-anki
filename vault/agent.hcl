auto_auth {
  method "approle" {
    mount_path = "auth/approle"
    config = {
      role_id_file_path = "/vault/bootstrap/role_id"
      secret_id_file_path = "/vault/bootstrap/secret_id"
      remove_secret_id_file_after_reading = false
    }
  }
}

template_config {
  static_secret_render_interval = "1m"
}

template {
  contents = "{{ with secret \"kv/data/amgi-anki\" }}{{ .Data.data.ANKI_USERNAME }}:{{ .Data.data.ANKI_PASSWORD }}{{ end }}"
  destination = "/render/sync/anki_user"
  perms = "0444"
  backup = false
  error_on_missing_key = true
}

template {
  contents = <<-EOT
    {{ with secret "kv/data/amgi-anki" -}}
    {"token": {{ .Data.data.BOT_TOKEN | toJSON }}, "user_id": {{ .Data.data.TELEGRAM_USER_ID | toJSON }}}
    {{- end }}
  EOT
  destination = "/render/bot/settings.json"
  perms = "0444"
  backup = false
  error_on_missing_key = true
}
