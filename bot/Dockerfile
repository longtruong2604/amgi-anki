FROM python:3.12-slim
RUN mkdir /state && chown 12001:12001 /state
COPY bot.py /app/bot.py
USER 12001:12001
ENTRYPOINT ["python","-u","/app/bot.py"]
