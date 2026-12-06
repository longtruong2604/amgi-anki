FROM python:3.12-slim
RUN pip install --no-cache-dir anki==26.8.1 && mkdir /data && chown 10001:10001 /data
COPY --chmod=0755 start.sh /usr/local/bin/start-anki
USER 10001:10001
ENTRYPOINT ["/usr/local/bin/start-anki"]
