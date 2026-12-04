import json
import sqlite3
import unittest
from unittest.mock import patch
from bot import authorized, claim, read_settings


class Commands(unittest.TestCase):
    def test_filters(self):
        msg = {"from": {"id": 17}, "chat": {"type": "private", "id": 17},
               "text": "/restart_anki", "date": 100}
        self.assertTrue(authorized(msg, 17, 220))
        self.assertFalse(authorized(msg, 17, 221))
        for change in [{"chat": {"type": "group", "id": 17}}, {"from": {"id": 42}},
                       {"text": "/restart_anki extra"}, {"date": 222}]:
            self.assertFalse(authorized(msg | change, 17, 220))

    def test_duplicate(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE handled (id INTEGER PRIMARY KEY, received INTEGER)")
        self.assertTrue(claim(db, 12, 100))
        self.assertFalse(claim(db, 12, 101))

    def test_token_rotation_and_redelivery(self):
        from bot import run

        old, new = "1:old", "1:new"
        events = []
        message = {"from": {"id": 17}, "chat": {"type": "private", "id": 17},
                   "text": "/restart_anki", "date": 100}

        def telegram(token, method, **params):
            events.append((token, method))
            if method == "getWebhookInfo":
                return {"url": ""}
            if method == "getUpdates":
                return [{"update_id": 7, "message": message}]
            return True

        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        settings = [json.dumps({"token": token, "user_id": 17}) for token in (old, new)]
        with (patch("bot.sqlite3.connect", return_value=db),
              patch("bot.Path.read_text", side_effect=[*settings, KeyboardInterrupt]),
              patch("bot.api", side_effect=telegram),
              patch("bot.time.time", return_value=100),
              patch("bot.restart", return_value="healthy") as restart):
            with self.assertRaises(KeyboardInterrupt):
                run()
        restart.assert_called_once()
        self.assertEqual(events, [(old, "getWebhookInfo"), (old, "getUpdates"),
                                  (old, "sendMessage"), (new, "getWebhookInfo"),
                                  (new, "getUpdates")])

    def test_vault_settings_validate_the_telegram_user_id(self):
        for valid in (17, "17"):
            with patch("bot.Path.read_text", return_value=json.dumps({"token": "1:token", "user_id": valid})):
                self.assertEqual(read_settings(), ("1:token", 17))
        for invalid in (None, True, -17, "17.5"):
            with patch("bot.Path.read_text", return_value=json.dumps({"token": "1:token", "user_id": invalid})):
                with self.assertRaises(ValueError):
                    read_settings()

    def test_waits_for_new_ready_pod(self):
        from bot import restart

        old = {"metadata": {"uid": "a"}, "status": {"conditions": [{"type": "Ready", "status": "True"}]}}
        new = {"metadata": {"uid": "b"}}
        with (patch("bot.pod_request", side_effect=[old, {}, old, None, new, new | {"status": old["status"]}]) as api,
              patch("bot.time.sleep")):
            self.assertEqual(restart(), "Anki restarted and is healthy.")
        self.assertEqual(api.call_args_list[1].args[1]["preconditions"], {"uid": "a"})
