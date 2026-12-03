FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends openssh-client && rm -rf /var/lib/apt/lists/* && mkdir /state && chown 12001:12001 /state
COPY bot.py /app/bot.py
USER 12001:12001
ENTRYPOINT ["python","-u","/app/bot.py"]
