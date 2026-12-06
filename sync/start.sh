#!/bin/sh
set -eu

credentials=/run/secrets/anki_user
while [ ! -s "$credentials" ]; do
    sleep 2
done

SYNC_USER1=$(cat "$credentials")
export SYNC_USER1
exec python -m anki.syncserver
