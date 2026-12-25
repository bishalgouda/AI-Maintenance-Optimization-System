FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv/maintenance
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 maintenance && useradd --uid 10001 --gid 10001 --create-home maintenance \
    && mkdir data && chown maintenance:maintenance data
COPY requirements.txt requirements-postgres.txt ./
RUN python -m pip install --upgrade pip==26.3 && python -m pip install -r requirements-postgres.txt && python -m pip check
COPY app app
COPY frontend frontend
COPY artifacts artifacts
COPY encoder encoder
COPY knowledge knowledge
COPY replay replay
COPY scripts scripts
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=6s --start-period=60s --retries=4 CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/ready', timeout=4)"]
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers"]
