import http.client
import json
import re
import sqlite3
import ssl
import time
from pathlib import Path

SETTINGS = Path("/run/anki-telegram/settings.json")
RESTART_COMMAND = "restart_anki"


def read_settings():
    settings = json.loads(SETTINGS.read_text())
    if not isinstance(settings, dict):
        raise ValueError("Expected Telegram settings object")
    token = str(settings.get("token", "")).strip()
    owner = str(settings.get("user_id", "")).strip()
    if not re.fullmatch(r"[0-9]+:[a-zA-Z0-9_-]+", token):
        raise ValueError("Invalid token format")
    if not re.fullmatch(r"[1-9][0-9]*", owner):
        raise ValueError("Expected positive Telegram user ID")
    return token, int(owner)


def api(token, method, **params):
    conn = http.client.HTTPSConnection("api.telegram.org", timeout=25)
    try:
        conn.request("POST", f"/bot{token}/{method}", json.dumps(params),
                     {"Content-Type": "application/json"})
        response = json.load(conn.getresponse())
        if not response["ok"]:
            raise RuntimeError(f"Telegram {method} failed")
        return response["result"]
    finally:
        conn.close()


def register_command_menu(token, owner):
    scope = {"type": "chat", "chat_id": owner}
    commands = (
        api(token, "getMyCommands", scope=scope)
        or api(token, "getMyCommands", scope={"type": "all_private_chats"})
        or api(token, "getMyCommands")
    )
    if any(command["command"] == RESTART_COMMAND for command in commands):
        return
    restart_command = {"command": RESTART_COMMAND, "description": "Restart the Anki sync server"}
    api(token, "setMyCommands", scope=scope, commands=[*commands, restart_command])


def authorized(message, owner, now):
    return (message.get("from", {}).get("id") == owner
            and message.get("chat", {}).get("type") == "private"
            and message["chat"].get("id") == owner
            and message.get("text") == f"/{RESTART_COMMAND}"
            and 0 <= now - message.get("date", 0) <= 120)


def claim(db, update_id, now):
    with db:
        db.execute("DELETE FROM handled WHERE received < ?", (now - 86400,))
        inserted = db.execute("INSERT OR IGNORE INTO handled VALUES (?, ?)", (update_id, now))
    return inserted.rowcount == 1


def pod_request(method, payload=None):
    credentials = Path("/kube")
    context = ssl.create_default_context(cafile=str(credentials / "ca.crt"))
    conn = http.client.HTTPSConnection("kubernetes.default.svc", context=context, timeout=5)
    try:
        headers = {"Authorization": "Bearer " + (credentials / "token").read_text().strip(),
                   "Content-Type": "application/json"}
        path = "/api/v1/namespaces/amgi-anki/pods/anki-sync-0"
        conn.request(method, path, json.dumps(payload) if payload else None, headers)
        response = conn.getresponse()
        if method == "GET" and response.status == 404:
            return None
        if not 200 <= response.status < 300:
            raise RuntimeError("Kubernetes request failed")
        return json.load(response)
    finally:
        conn.close()


def restart():
    try:
        original = pod_request("GET")
        if original is None:
            return "Anki pod is already absent."
        uid = original["metadata"]["uid"]
        pod_request("DELETE", {"apiVersion": "v1", "kind": "DeleteOptions",
                               "preconditions": {"uid": uid}})
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            pod = pod_request("GET")
            if pod and pod["metadata"]["uid"] != uid and any(
                c["type"] == "Ready" and c["status"] == "True"
                for c in pod.get("status", {}).get("conditions", [])
            ):
                return "Anki restarted and is healthy."
            time.sleep(1)
        return "Anki restart timed out."
    except (OSError, ValueError, RuntimeError, http.client.HTTPException):
        return "Anki restart or health check failed."


def run():
    db = sqlite3.connect("/state/updates.db")
    db.execute("CREATE TABLE IF NOT EXISTS handled (id INTEGER PRIMARY KEY, received INTEGER)")
    active = None
    offset = None
    menu_target = None
    menu_retry_at = 0
    while True:
        try:
            token, owner = read_settings()
            if active != token:
                if api(token, "getWebhookInfo")["url"]:
                    raise RuntimeError("Webhook already active")
                active, offset = token, None
            now = time.monotonic()
            if menu_target != (token, owner) or now >= menu_retry_at:
                menu_target = (token, owner)
                try:
                    register_command_menu(token, owner)
                except (OSError, ValueError, RuntimeError, http.client.HTTPException) as error:
                    menu_retry_at = time.monotonic() + 60
                    print("Telegram command menu registration will retry:", type(error).__name__)
                else:
                    menu_retry_at = float("inf")
            params = {} if offset is None else {"offset": offset}
            updates = api(token, "getUpdates", timeout=10, allowed_updates=["message"], **params)
            for update in updates:
                now = int(time.time())
                uid = update["update_id"]
                if authorized(update.get("message", {}), owner, now) and claim(db, uid, now):
                    status = restart()
                    print(status)
                    api(token, "sendMessage", chat_id=owner, text=status)
                offset = uid + 1
            if not updates:
                # Telegram can randomize the next ID after a week of inactivity.
                offset = None
        except (OSError, ValueError, RuntimeError, http.client.HTTPException) as error:
            print("Telegram receiver retrying:", type(error).__name__)
            time.sleep(5)


if __name__ == "__main__":
    run()
