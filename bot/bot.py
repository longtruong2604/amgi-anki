import http.client
import json
import os
import re
import sqlite3
import subprocess
import time
from pathlib import Path

TOKEN = Path("/run/anki-telegram/bot_token")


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


def authorized(message, owner, now):
    return (message.get("from", {}).get("id") == owner
            and message.get("chat", {}).get("type") == "private"
            and message["chat"].get("id") == owner
            and message.get("text") == "/restart_anki"
            and 0 <= now - message.get("date", 0) <= 120)


def claim(db, update_id, now):
    with db:
        db.execute("DELETE FROM handled WHERE received < ?", (now - 86400,))
        inserted = db.execute("INSERT OR IGNORE INTO handled VALUES (?, ?)", (update_id, now))
    return inserted.rowcount == 1


def restart():
    args = ["ssh", "-F", "/dev/null", "-T", "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=5", "-o", "IdentitiesOnly=yes",
            "-o", "StrictHostKeyChecking=yes", "-o", "UserKnownHostsFile=/ssh/known_hosts",
            "-i", "/ssh/id_ed25519", "anki-restart@host.docker.internal"]
    try:
        result = subprocess.run(args, timeout=100, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return "Anki restart timed out."
    return "Anki restarted and is healthy." if result.returncode == 0 else "Anki restart or health check failed."


def run():
    owner = int(os.environ["TELEGRAM_USER_ID"])
    if owner <= 0:
        raise ValueError("Expected positive TELEGRAM_USER_ID")
    db = sqlite3.connect("/state/updates.db")
    db.execute("CREATE TABLE IF NOT EXISTS handled (id INTEGER PRIMARY KEY, received INTEGER)")
    active = None
    offset = None
    while True:
        try:
            token = TOKEN.read_text().strip()
            if not re.fullmatch(r"[0-9]+:[a-zA-Z0-9_-]+", token):
                raise ValueError("Invalid token format")
            if active != token:
                if api(token, "getWebhookInfo")["url"]:
                    raise RuntimeError("Webhook already active")
                active, offset = token, None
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
