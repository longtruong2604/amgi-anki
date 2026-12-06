import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import release


SYNC = "sha256:" + "1" * 64
BOT = "sha256:" + "2" * 64


class DeployRelease(unittest.TestCase):
    def test_accepts_only_a_pair_of_immutable_digests(self):
        self.assertEqual(release.read_request(f"{SYNC} {BOT}\n"), (SYNC, BOT))
        for payload in (f"{SYNC} latest\n", f"{SYNC} {BOT} ; id\n", f"{SYNC}\n"):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                release.read_request(payload)

    def test_pulls_and_starts_the_pair_before_saving_it(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "images.env"
            observed = []

            def compose(*args, images, **kwargs):
                observed.append(args[0])
                self.assertFalse(state.exists())
                self.assertIn(f"@{SYNC}", images.read_text())
                self.assertIn(f"@{BOT}", images.read_text())

            with (patch.object(release, "ACTIVE_IMAGES", state),
                  patch.object(release, "current_images", return_value={}),
                  patch.object(release, "compose", side_effect=compose)):
                release.deploy(SYNC, BOT)

            self.assertEqual(observed, ["pull", "up"])
            self.assertIn(f"@{BOT}", state.read_text())

    def test_failed_start_restores_previous_pair(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "images.env"
            previous = "ANKI_SYNC_IMAGE=old-sync:1\nANKI_BOT_IMAGE=old-bot:1\n"
            state.write_text(previous)
            observed = []

            def compose(*args, images, **kwargs):
                observed.append((args[0], images.read_text()))
                if len(observed) == 2:
                    raise subprocess.CalledProcessError(1, "up")

            with (patch.object(release, "ACTIVE_IMAGES", state),
                  patch.object(release, "compose", side_effect=compose)):
                with self.assertRaises(subprocess.CalledProcessError):
                    release.deploy(SYNC, BOT)

            self.assertEqual(observed[-1], ("up", previous))
            self.assertEqual(state.read_text(), previous)
