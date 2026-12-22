set -e
mkdir -p ~/models ~/llama; cd ~/llama
if [ ! -d bin ]; then
  T=b13595; curl -sSL -o l.tgz https://github.com/ggml-org/llama.cpp/releases/download/$T/llama-$T-bin-ubuntu-x64.tar.gz; mkdir bin; tar xzf l.tgz -C bin --strip-components=1; fi
F=$(curl -sS "https://huggingface.co/api/models/$REPO" | python3 -c "
import json,sys
f=[x['rfilename'] for x in json.load(sys.stdin)['siblings'] if x['rfilename'].endswith('.gguf') and 'mmproj' not in x['rfilename'].lower() and 'mtp' not in x['rfilename'].lower()]
print(next(x for x in f if 'Q4_K_M' in x))")
echo "file $F"; M=~/models/$(basename "$F"); [ -f "$M" ] || curl -sSL -o "$M" "https://huggingface.co/$REPO/resolve/main/$F"; ls -la "$M"
S=$(find ~/llama/bin -name llama-server -type f | head -1); export LD_LIBRARY_PATH=$(dirname "$S")
nohup "$S" -m "$M" -c 4096 -np 1 -t 4 --port 8080 > ~/server.log 2>&1 &
for i in $(seq 1 120); do curl -sf http://127.0.0.1:8080/health >/dev/null && break; sleep 1; done; curl -sf http://127.0.0.1:8080/health || { tail -30 ~/server.log; exit 1; }
