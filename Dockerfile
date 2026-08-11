# syntax=docker/dockerfile:1

ARG TARGETPLATFORM

FROM --platform=${TARGETPLATFORM} debian:bookworm-slim AS deno-runtime

ARG TARGETPLATFORM
ARG DENO_VERSION=2.4.0
ARG DENO_SHA256=87666ac59907bcfd63948c61169fcaf3a853962ddf575de2b564541f78dace69

RUN test "${TARGETPLATFORM}" = "linux/amd64" \
    && apt-get update \
    && apt-get install --no-install-recommends --yes ca-certificates curl unzip \
    && curl --fail --location --silent --show-error --output /tmp/deno.zip \
      "https://github.com/denoland/deno/releases/download/v${DENO_VERSION}/deno-x86_64-unknown-linux-gnu.zip" \
    && printf '%s  %s\n' "${DENO_SHA256}" /tmp/deno.zip | sha256sum --check --status \
    && install --directory --mode=0755 /opt/deno \
    && unzip -q /tmp/deno.zip -d /opt/deno \
    && chmod 0755 /opt/deno/deno \
    && /opt/deno/deno --version | head -n 1 | grep -Eq "^deno ${DENO_VERSION}( |$)" \
    && rm -f /tmp/deno.zip \
    && rm -rf /var/lib/apt/lists/*

FROM --platform=${TARGETPLATFORM} python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app \
    TMPDIR=/tmp/bukae-ai \
    DENO_DIR=/tmp/bukae-ai/deno \
    XDG_CACHE_HOME=/tmp/bukae-ai/cache

WORKDIR /app

RUN apt-get update \
    && apt-get install --no-install-recommends --yes ca-certificates ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY --from=deno-runtime /opt/deno/deno /usr/local/bin/deno

COPY requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --requirement requirements.txt

COPY src ./src

RUN groupadd --system --gid 10001 bukae \
    && useradd --system --uid 10001 --gid 10001 --create-home --home-dir /home/bukae bukae \
    && install --directory --owner=10001 --group=10001 --mode=0750 /tmp/bukae-ai \
    && chown --recursive bukae:bukae /app

USER bukae

CMD ["python", "-m", "src.platform.temporal_worker"]
