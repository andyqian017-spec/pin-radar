#!/usr/bin/env bash
# Start two small open models on this machine: one answers questions, one turns
# headlines into vectors. Free: no account, no key.
# Files are pinned by checksum, so a changed upload is refused.
set -euo pipefail
DIR="${MODEL_DIR:-$HOME/radar-model}"
LLAMA=b13595
LLAMA_SHA=a7a16bb3e3af3a8a4e88c279bc6b7edcb3de1b3d1246dc021cc6a6b147eb03fc
MODEL=Qwen3.5-4B-Q4_K_M.gguf
MODEL_SHA=00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4
EMBED=bge-m3-Q8_0.gguf
EMBED_SHA=950f4a8e5e19477a6d3c26d2f162233c20002c601f75e4b002e3239997821167
mkdir -p "$DIR"; cd "$DIR"
SUM=sha256sum; command -v sha256sum >/dev/null || SUM="shasum -a 256"
get() { # url file sha
  [ -f "$2" ] || curl -fsSL --retry 4 --retry-all-errors -o "$2.part" "$1"
  [ -f "$2" ] || mv "$2.part" "$2"
  echo "$3  $2" | $SUM -c - || { rm -f "$2"; exit 1; }
}
LINUX=no; [ "$(uname -sm)" = "Linux x86_64" ] && LINUX=yes
[ $LINUX = no ] || get "https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA/llama-$LLAMA-bin-ubuntu-x64.tar.gz" llama.tgz "$LLAMA_SHA"
get "https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main/$MODEL" "$MODEL" "$MODEL_SHA"
get "https://huggingface.co/gpustack/bge-m3-GGUF/resolve/main/$EMBED" "$EMBED" "$EMBED_SHA"
if [ $LINUX = yes ]; then
  rm -rf bin; mkdir bin; tar xzf llama.tgz -C bin --strip-components=1
  SERVER=$(find "$DIR/bin" -name llama-server -type f | head -1)
  export LD_LIBRARY_PATH; LD_LIBRARY_PATH=$(dirname "$SERVER")
else  # on a Mac: brew install llama.cpp
  SERVER=$(command -v llama-server) || { echo "llama-server is missing. On a Mac: brew install llama.cpp"; exit 1; }
fi
nohup "$SERVER" -m "$MODEL" -c 10240 -np 5 -t 4 --host 127.0.0.1 --port 8080 > server.log 2>&1 &
nohup "$SERVER" -m "$EMBED" --embeddings --pooling cls -c 8192 -b 2048 -ub 2048 -np 8 -t 4 --host 127.0.0.1 --port 8081 > embed.log 2>&1 &
for _ in $(seq 1 120); do
  curl -sf http://127.0.0.1:8080/health >/dev/null && curl -sf http://127.0.0.1:8081/health >/dev/null && exit 0
  sleep 1
done
tail -30 server.log embed.log; exit 1
