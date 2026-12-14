#!/usr/bin/env bash
# Self-diagnostics for AI Video Factory («Цех»).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

if [[ -f "${REPO_ROOT}/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "${REPO_ROOT}/.env"
  set +a
fi

ok=0
warn=0
fail=0

pass() { echo "  [OK]       $1"; ok=$((ok + 1)); }
note() { echo "  [OPTIONAL] $1"; warn=$((warn + 1)); }
err()  { echo "  [FAIL]     $1"; fail=$((fail + 1)); }

echo "=== AI Video Factory Doctor ==="

# 1. System tools
for cmd in python3 node npm ffmpeg ffprobe psql; do
  if command -v "$cmd" >/dev/null 2>&1; then
    pass "$cmd -> $(command -v "$cmd")"
  else
    err "$cmd not found in PATH"
  fi
done

# 2. Canonical symlinks & venv
PY="${VF_PYTHON:-/opt/video-factory/venv/bin/python}"
if [[ -x "$PY" ]]; then
  pass "Python venv: $PY ($("$PY" --version 2>&1))"
else
  err "Python venv missing: $PY (run ./install.sh)"
fi

for link in /opt/video-factory /opt/video-factory-own-broll /opt/video-factory-network /opt/video-factory-carousel /opt/video-factory-images /opt/video-factory-scout /opt/video-factory-gift /opt/video-factory-compute; do
  if [[ -d "$link" ]]; then
    pass "Service path ready: $link"
  else
    err "Missing service path: $link (run ./install.sh)"
  fi
done

# 3. Core Python imports & PostgreSQL connectivity
if [[ -x "$PY" ]]; then
  if PYTHONPATH="${REPO_ROOT}/services/core/app" "$PY" -c "import controlroom.api, factory.store, factory.worker, onnxruntime, tokenizers, PIL, playwright" 2>/dev/null; then
    pass "Core Python modules & dependencies import cleanly"
  else
    err "Core Python import failed (check requirements.txt)"
  fi

  if PYTHONPATH="${REPO_ROOT}/services/core/app" "$PY" -c "from factory.store import Store; s=Store(); exec('with s.tx() as c: c.execute(\"SELECT 1\")')" 2>/dev/null; then
    pass "PostgreSQL connection & schema OK (${FACTORY_SCHEMA:-production})"
  else
    note "PostgreSQL not reachable with current FACTORY_DSN (start Postgres and run scripts/init-db.py)"
  fi
fi

# 4. React Control Room UI build
if [[ -f "${REPO_ROOT}/services/core/app/controlroom/web-next/index.html" ]]; then
  pass "React Control Room UI built (web-next/index.html)"
else
  err "React UI not built yet (run: cd services/core/panel-src && npm install && npm run build)"
fi

# 5. Local MiniLM RAG model
RAG_DIR="${RAG_MODEL_DIR:-/var/lib/video-factory/writer-rag}"
if [[ -f "${RAG_DIR}/model.onnx" && -f "${RAG_DIR}/tokenizer.json" ]]; then
  pass "Local MiniLM RAG ONNX model ready in ${RAG_DIR}"
else
  note "MiniLM RAG model not downloaded yet (run ./scripts/download-rag-model.sh)"
fi

# 6. Audio starter pack
if [[ -f "${REPO_ROOT}/services/broll-engine/assets/sfx/pop.mp3" && -f "${REPO_ROOT}/services/broll-engine/assets/music/track-1111.mp3" ]]; then
  pass "Starter SFX & music audio assets present"
else
  note "Audio files not generated yet (run python3 scripts/generate-demo-audio.py)"
fi

# 7. User-provided API keys & CLI agents (never bundled!)
check_key() {
  local var="$1"
  local val="${!var:-}"
  if [[ -n "$val" && "$val" != your_* && "$val" != *change_me* ]]; then
    pass "Env key configured: ${var}"
  else
    note "Env key not set yet: ${var} (configure in .env when ready to use this provider)"
  fi
}

check_key GEMINI_API_KEY
check_key OPENAI_API_KEY
check_key ANTHROPIC_API_KEY
check_key ELEVENLABS_API_KEY
check_key HEYGEN_API_KEY
check_key RUNPOD_API_KEY

for cli in claude codex agy; do
  if command -v "$cli" >/dev/null 2>&1; then
    pass "Agent CLI found: $cli"
  else
    note "Agent CLI not on PATH: $cli (install if using CLI-agent video production)"
  fi
done

# 8. Live endpoint check
if curl -fsS "http://127.0.0.1:${VF_STUDIO_PORT:-8879}/health" >/dev/null 2>&1; then
  pass "Live Control Room healthy on http://127.0.0.1:${VF_STUDIO_PORT:-8879}"
else
  note "Control Room not currently running (start with ./scripts/start.sh)"
fi

echo ""
echo "Summary: ${ok} OK, ${warn} optional/not configured, ${fail} failed."
[[ "$fail" -eq 0 ]]
