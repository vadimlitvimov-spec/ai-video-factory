FROM python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

# System packages: FFmpeg, Node.js 22, PostgreSQL client, curl, git, Chromium libs
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends \
      ca-certificates curl git jq gnupg \
      ffmpeg postgresql-client \
      libpq-dev build-essential \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y -qq --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY . /app

# Make scripts & CLI binaries executable and create canonical /opt/video-factory* links
RUN chmod +x /app/install.sh /app/scripts/*.sh /app/scripts/*.py /app/docker/entrypoint.sh \
      /app/services/broll-engine/bin/* \
      /app/services/carousel-studio/bin/* \
      /app/services/network-orchestrator/bin/* \
    && ln -sfn /app/services/core                 /opt/video-factory \
    && ln -sfn /app/services/broll-engine         /opt/video-factory-own-broll \
    && ln -sfn /app/services/network-orchestrator /opt/video-factory-network \
    && ln -sfn /app/services/carousel-studio      /opt/video-factory-carousel \
    && ln -sfn /app/services/image-studio         /opt/video-factory-images \
    && ln -sfn /app/services/donor-scout          /opt/video-factory-scout \
    && ln -sfn /app/services/gift-agent           /opt/video-factory-gift \
    && ln -sfn /app/services/gpu-compute-offload  /opt/video-factory-compute \
    && ln -sfn /opt/video-factory-own-broll/bin/own-broll /usr/local/bin/own-broll \
    && ln -sfn /opt/video-factory-carousel/bin/carousel   /usr/local/bin/carousel \
    && ln -sfn /opt/video-factory-network/bin/net         /usr/local/sbin/net \
    && ln -sfn /app/scripts/login-link.sh                 /usr/local/bin/vf-login \
    && ln -sfn /app/scripts/doctor.sh                     /usr/local/bin/vf-doctor

# Create Python venv & install dependencies (+ Playwright Chromium)
RUN python3 -m venv /opt/video-factory/venv \
    && /opt/video-factory/venv/bin/pip install --upgrade pip wheel -q \
    && /opt/video-factory/venv/bin/pip install -r /app/requirements.txt -q \
    && /opt/video-factory/venv/bin/playwright install chromium \
    && /opt/video-factory/venv/bin/playwright install-deps chromium \
    && ln -sfn /opt/video-factory/venv /opt/video-factory-images/venv \
    && rm -rf /var/lib/apt/lists/*

# Build React 19 + TypeScript Control Room web panel
RUN cd /app/services/core/panel-src \
    && npm install --no-audit --no-fund \
    && npm run build \
    && rm -rf /app/services/core/app/controlroom/web-next \
    && mkdir -p /app/services/core/app/controlroom/web-next \
    && cp -a /app/services/core/panel-src/dist/. /app/services/core/app/controlroom/web-next/ \
    && rm -rf /app/services/core/panel-src/node_modules

# Generate royalty-free procedural starter SFX & music assets
RUN /opt/video-factory/venv/bin/python /app/scripts/generate-demo-audio.py

EXPOSE 8879 8877 8765 8895

ENTRYPOINT ["/app/docker/entrypoint.sh"]
