exit_after_auth = true

auto_auth {
  method "kubernetes" {
    mount_path = "auth/kubernetes"
    config = {
      role = "anki-sync"
      token_path = "/vault-auth/token"
    }
  }
}

template {
  contents = "{{ with secret \"kv/data/amgi-anki\" }}{{ .Data.data.ANKI_USERNAME }}:{{ .Data.data.ANKI_PASSWORD }}{{ end }}"
  destination = "/run/secrets/anki_user"
  perms = "0400"
  backup = false
  error_on_missing_key = true
}
