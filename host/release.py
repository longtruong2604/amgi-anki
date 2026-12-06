#!/usr/bin/python3 -I
"""Deploy two published Anki images using the root-owned Compose checkout."""

import fcntl
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT = Path("/opt/amgi-anki")
ACTIVE_IMAGES = Path("/etc/amgi-anki/ci-images.env")
LOCK = Path("/run/amgi-anki/restart.lock")
REGISTRY = "ghcr.io/longtruong2604/amgi-anki"
SERVICES = {"anki-sync": "ANKI_SYNC_IMAGE", "telegram-bot": "ANKI_BOT_IMAGE"}
START = ("up", "-d", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "120")
DIGEST = r"sha256:[0-9a-f]{64}"


def read_request(payload):
    match = re.fullmatch(rf"({DIGEST}) ({DIGEST})\n?", payload)
    if not match:
        raise ValueError("Expected two sha256 image digests")
    return match.groups()


def docker(*args, capture_output=False):
    return subprocess.run(
        ["/usr/bin/docker", *args],
        env={"HOME": "/root", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"},
        stdin=subprocess.DEVNULL, text=True, check=True,
        capture_output=capture_output, timeout=180,
    )


def compose(*args, images=None, capture_output=False):
    command = [
        "compose", "--project-directory", str(PROJECT),
        "--env-file", str(PROJECT / ".env"), "-f", str(PROJECT / "compose.yaml"),
    ]
    if images:
        command += ["--env-file", str(images)]
    return docker(*command, *args, capture_output=capture_output)


def current_images():
    refs = {}
    for service, key in SERVICES.items():
        container_id = compose("ps", "--all", "--quiet", service, capture_output=True).stdout.strip()
        if not container_id:
            return {}
        value = docker("inspect", "--format", "{{.Config.Image}}", container_id, capture_output=True).stdout.strip()
        if not re.fullmatch(r"[a-zA-Z0-9._/:@-]+", value):
            raise ValueError("Unexpected current image reference")
        refs[key] = value
    return refs


def write_image_file(path, refs):
    path.write_text("".join(f"{key}={value}\n" for key, value in refs.items()))


def deploy(sync_digest, bot_digest):
    with tempfile.TemporaryDirectory(prefix=".release-", dir=ACTIVE_IMAGES.parent) as directory:
        stage = Path(directory)
        candidate = stage / "candidate.env"
        write_image_file(candidate, {
            "ANKI_SYNC_IMAGE": f"{REGISTRY}-sync@{sync_digest}",
            "ANKI_BOT_IMAGE": f"{REGISTRY}-bot@{bot_digest}",
        })

        previous = ACTIVE_IMAGES if ACTIVE_IMAGES.exists() else None
        if previous is None and (refs := current_images()):
            previous = stage / "previous.env"
            write_image_file(previous, refs)

        compose("pull", *SERVICES, images=candidate)
        try:
            compose(*START, *SERVICES, images=candidate)
        except (subprocess.SubprocessError, OSError):
            if previous:
                print("Deployment failed. Restoring the previous image pair.", file=sys.stderr)
                compose(*START, *SERVICES, images=previous)
            raise
        os.replace(candidate, ACTIVE_IMAGES)
        print("Anki images deployed.")


def main():
    try:
        digests = read_request(sys.stdin.readline(160))
        with LOCK.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            deploy(*digests)
    except BlockingIOError:
        print("Anki is already deploying or restarting.", file=sys.stderr)
        return 1
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Anki deployment failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
