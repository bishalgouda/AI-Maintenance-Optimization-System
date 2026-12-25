FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv/maintenance
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 ca-certificates && rm -rf /var/lib/apt/lists/* \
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
ENV OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false MALLOC_ARENA_MAX=2
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=6s --start-period=60s --retries=4 CMD ["python","-c","import urllib.request; from scripts.serve import port; urllib.request.urlopen(f'http://127.0.0.1:{port()}/api/ready', timeout=4)"]
CMD ["python","-m","scripts.serve"]
