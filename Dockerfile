FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    SCANOVHWEB_HOST=127.0.0.1 \
    SCANOVHWEB_PORT=4001 \
    APP_TIMEZONE=Europe/Paris \
    DATA_DIR=/data

COPY scanovhweb ./scanovhweb
RUN pip install --no-cache-dir tzdata && mkdir -p /data

VOLUME ["/data"]
EXPOSE 4001
CMD ["python", "-m", "scanovhweb"]
