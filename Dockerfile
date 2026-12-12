FROM python:3.12-slim

# No third-party Python packages: the server uses the standard library only.
ENV PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    PORT=8080

WORKDIR /app
COPY app/ /app/

RUN mkdir -p /data

EXPOSE 8080
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/config', timeout=3)"

CMD ["python", "server.py"]
