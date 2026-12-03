FROM python:3.12-slim
RUN pip install --no-cache-dir anki==26.8.1 && mkdir /data && chown 10001:10001 /data
USER 10001:10001
ENTRYPOINT ["sh","-ec","export SYNC_USER1=\"$(cat /run/secrets/anki_user)\"; exec python -m anki.syncserver"]
