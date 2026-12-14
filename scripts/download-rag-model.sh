#!/usr/bin/env bash
# Download the quantized multilingual MiniLM ONNX model used by local Writer RAG & Graphics RAG.
# Zero external API calls required at inference time once downloaded.
set -euo pipefail

DEST="${RAG_MODEL_DIR:-/var/lib/video-factory/writer-rag}"
REV="2c4055b12046f11709e9df2c122e59ffbdc2f900"
BASE_URL="https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/resolve/${REV}"

mkdir -p "$DEST"

download_if_missing() {
  local url="$1"
  local out="$2"
  local expected_prefix="$3"
  if [[ -f "$out" ]]; then
    local got
    got="$(sha256sum "$out" | awk '{print $1}')"
    if [[ "$got" == ${expected_prefix}* ]]; then
      echo "[rag-model] already present and verified: $out"
      return 0
    fi
  fi
  echo "[rag-model] downloading $(basename "$out")..."
  curl -fL --retry 3 --retry-delay 2 "$url" -o "${out}.tmp"
  local got
  got="$(sha256sum "${out}.tmp" | awk '{print $1}')"
  if [[ "$got" != ${expected_prefix}* ]]; then
    rm -f "${out}.tmp"
    echo "[rag-model] ERROR: SHA-256 mismatch for $out (got $got, expected prefix $expected_prefix)" >&2
    exit 1
  fi
  mv "${out}.tmp" "$out"
  echo "[rag-model] verified: $out (${got:0:12}...)"
}

download_if_missing "${BASE_URL}/onnx/model_quantized.onnx" "${DEST}/model.onnx" "66fc00f5"
download_if_missing "${BASE_URL}/tokenizer.json" "${DEST}/tokenizer.json" "b60b6b43"
echo "[rag-model] ready in ${DEST}"
