vault {
  address = "https://vault.example.com:8200"
}
auto_auth {
  method "approle" {
    config = {
      role_id_file_path = "/etc/anki-vault/role_id"
      secret_id_file_path = "/etc/anki-vault/secret_id"
      remove_secret_id_file_after_reading = false
    }
  }
}
template_config {
  static_secret_render_interval = "1m"
}
template {
  contents = "{{ with secret \"kv/data/anki/telegram\" }}{{ .Data.data.bot_token }}{{ end }}"
  destination = "/run/anki-telegram/bot_token"
  perms = "0440"
  backup = false
  error_on_missing_key = true
}
