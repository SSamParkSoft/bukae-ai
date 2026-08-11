# syntax=docker/dockerfile:1

ARG TARGETPLATFORM
FROM --platform=${TARGETPLATFORM} python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app

RUN apt-get update \
    && apt-get install --no-install-recommends --yes ca-certificates ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --requirement requirements.txt

COPY src ./src

RUN groupadd --system --gid 10001 bukae \
    && useradd --system --uid 10001 --gid 10001 --create-home --home-dir /home/bukae bukae \
    && install --directory --owner=10001 --group=10001 --mode=0750 /tmp/bukae-ai \
    && chown --recursive bukae:bukae /app

USER bukae

CMD ["python", "-m", "src.platform.temporal_worker"]
