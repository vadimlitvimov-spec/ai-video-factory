# syntax=docker/dockerfile:1
FROM node:22-bookworm-slim AS panel
WORKDIR /ui
COPY services/core/panel-src/package*.json ./
RUN npm ci --no-audit --no-fund
COPY services/core/panel-src/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/vf-browsers \
    PATH=/opt/video-factory/venv/bin:$PATH \
    PYTHONPATH=/app/services/core/app:/app/services/network-orchestrator \
    VF_RUN_DIR=/tmp/vf-run VF_LOCAL_MODE=1 NET_DRY_RUN=1 \
    AUTO_DOWNLOAD_RAG_MODEL=false

# Keep node available to the renderers, without carrying the panel build/cache.
COPY --from=panel /usr/local/bin/node /usr/local/bin/node
COPY --from=panel /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
 && apt-get update -qq \
 && apt-get install -y --no-install-recommends \
    ca-certificates curl git jq ripgrep ffmpeg postgresql-client \
    espeak-ng fonts-dejavu-core fontconfig libstdc++6 libgomp1 libatomic1 \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd -g 10001 factory \
 && useradd --uid 10001 --gid factory --create-home --shell /bin/bash factory

WORKDIR /app
COPY requirements.txt ./
RUN mkdir -p /app/services/core \
 && ln -s /app/services/core /opt/video-factory \
 && python3 -m venv /opt/video-factory/venv \
 && /opt/video-factory/venv/bin/python -m pip install -q --upgrade pip \
 && /opt/video-factory/venv/bin/python -m pip install -q -r requirements.txt
ARG INSTALL_CHROMIUM=1
RUN if [ "$INSTALL_CHROMIUM" = "1" ]; then \
      playwright install --with-deps chromium && chmod -R a+rX /opt/vf-browsers; \
    fi \
 && rm -rf /var/lib/apt/lists/*

COPY services/ services/
COPY scripts/ scripts/
COPY docker/entrypoint.sh docker/entrypoint.sh
COPY --from=panel /ui/dist/ services/core/app/controlroom/web-next/
RUN chmod +x scripts/*.sh scripts/*.py docker/entrypoint.sh services/*/bin/* \
 && ln -s /app/services/broll-engine /opt/video-factory-own-broll \
 && ln -s /app/services/network-orchestrator /opt/video-factory-network \
 && ln -s /app/services/carousel-studio /opt/video-factory-carousel \
 && ln -s /app/services/image-studio /opt/video-factory-images \
 && ln -s /app/services/donor-scout /opt/video-factory-scout \
 && ln -s /app/services/gift-agent /opt/video-factory-gift \
 && ln -s /app/services/gpu-compute-offload /opt/video-factory-compute \
 && ln -s /opt/video-factory/venv /opt/video-factory-images/venv \
 && ln -s /opt/video-factory-own-broll/bin/own-broll /usr/local/bin/own-broll \
 && ln -s /opt/video-factory-carousel/bin/carousel /usr/local/bin/carousel \
 && ln -s /opt/video-factory-network/bin/net /usr/local/bin/net \
 && ln -s /app/scripts/net.sh /usr/local/bin/vf-net \
 && ln -s /app/scripts/login-link.sh /usr/local/bin/vf-login \
 && ln -s /app/scripts/doctor.sh /usr/local/bin/vf-doctor \
 && python scripts/generate-demo-audio.py \
 && install -d -o factory -g factory -m 0700 /srv/video-factory /var/lib/video-factory /var/lib/video-factory-images \
 && for config in services/broll-engine/config/*.example.json services/carousel-studio/config/*.example.json; do \
      service=${config%/config/*}; name=${config##*/}; \
      ln -s "/var/lib/video-factory/config/${service##*/}/${name%.example.json}.json" "$service/${name%.example.json}.json"; \
    done
ENV VF_STUDIOS=${INSTALL_CHROMIUM} VF_BUNDLED_STUDIOS=/opt/vf-studios
RUN install -d -o factory -g factory /opt/vf-studios
USER factory
RUN if [ "$INSTALL_CHROMIUM" = "1" ]; then \
      python scripts/prepare-studios.py --root /opt/vf-studios; \
    fi
EXPOSE 8879
ENTRYPOINT ["/app/docker/entrypoint.sh"]
