FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    IPMCS_DB_PATH=/data/ipmcs.db

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

RUN groupadd --gid 10001 ipmcs \
    && useradd --uid 10001 --gid 10001 \
       --no-create-home --shell /usr/sbin/nologin ipmcs \
    && mkdir -p /data \
    && chown ipmcs:ipmcs /data

COPY . .

USER ipmcs

EXPOSE 8000

CMD ["sh", "-c", "python database_admin.py status && exec uvicorn main:app --host 0.0.0.0 --port 8000"]
