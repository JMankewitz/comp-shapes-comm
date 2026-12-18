#!/bin/bash
# Pass 1 inside ONE nlprun GPU job: start a vLLM server on the job's own node,
# send the run's requests to it, then shut it down. Nothing listens outside the
# job, so no port forwarding is needed.
#
# Run from the project dir, through nlprun (see CLUSTER.md in this folder):
#
#   nlprun -q sphinx -g 1 -r 100G -c 8 -p normal -a compshapes-vllm \
#     'cd /nlp/scr/jmank/comp-shapes && MODEL=Qwen/Qwen3-32B RUN=analysis/annotation/llm/runs/dev_pass1_try1 LIMIT=5 bash analysis/annotation/llm/run_pass1_job.sh'
#
# Settings (environment variables):
#   MODEL       Hugging Face id or local path (required)
#   RUN         run folder holding requests.jsonl (required)
#   TP          GPUs to split the model over (default 1; match nlprun -g)
#   LIMIT       send at most this many requests (default: all not yet done)
#   EXTRA       JSON added to every request (default turns Qwen3 thinking off)
#   STRUCTURED  json_schema | guided_json | none (default json_schema)
#   MAX_LEN     vLLM context length (default 8192; pass 1 needs ~5k)
#   MAX_TOKENS  answer length limit (default 2048)
#   CONCURRENCY requests in flight at once (default 16; vLLM batches them)

set -euo pipefail

: "${MODEL:?set MODEL}"
: "${RUN:?set RUN}"
TP=${TP:-1}
LIMIT=${LIMIT:-}
EXTRA=${EXTRA:-'{"chat_template_kwargs": {"enable_thinking": false}}'}
STRUCTURED=${STRUCTURED:-json_schema}
MAX_LEN=${MAX_LEN:-8192}
MAX_TOKENS=${MAX_TOKENS:-2048}
CONCURRENCY=${CONCURRENCY:-16}
LLM=analysis/annotation/llm

if [ ! -f "$RUN/requests.jsonl" ]; then
    echo "No $RUN/requests.jsonl. Build it on the laptop and rsync the run folder up first."
    exit 1
fi
if [ -z "${HF_HOME:-}" ]; then
    echo "HF_HOME is empty: ~/.bashrc was not sourced. Weights would go to your home quota. Stopping."
    exit 1
fi

# A port unlikely to collide with another user's server on the same node.
PORT=$((20000 + RANDOM % 20000))
LOG="$RUN/vllm_server.log"

# Record what this run used, for the freeze record.
{
    echo "host: $(hostname)"
    echo "started: $(date -Iseconds)"
    echo "model: $MODEL"
    echo "tensor_parallel: $TP"
    echo "vllm: $(python -c 'import vllm; print(vllm.__version__)')"
    nvidia-smi --query-gpu=name,memory.total --format=csv,noheader | sed 's/^/gpu: /'
} > "$RUN/job_info.txt"
cat "$RUN/job_info.txt"

vllm serve "$MODEL" --host 127.0.0.1 --port "$PORT" \
    --tensor-parallel-size "$TP" --max-model-len "$MAX_LEN" --seed 0 \
    > "$LOG" 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null || true' EXIT

echo "waiting for vLLM on port $PORT (log: $LOG) ..."
if ! python - "$PORT" "$SERVER" <<'EOF'
import os, sys, time, urllib.request
port, pid = sys.argv[1], int(sys.argv[2])
for _ in range(360):                      # up to an hour for big weights
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=5)
        print("server is up"); sys.exit(0)
    except Exception:
        pass
    try:
        os.kill(pid, 0)                   # still alive?
    except OSError:
        print("vLLM exited before it was ready"); sys.exit(1)
    time.sleep(10)
print("vLLM not ready after an hour"); sys.exit(1)
EOF
then
    tail -40 "$LOG"
    exit 1
fi

python "$LLM/run_requests.py" \
    --requests "$RUN/requests.jsonl" --out "$RUN/responses.jsonl" \
    --base-url "http://127.0.0.1:$PORT/v1" --model "$MODEL" \
    --schema "$LLM/schema_pass1.json" --structured "$STRUCTURED" \
    --max-tokens "$MAX_TOKENS" --extra "$EXTRA" --concurrency "$CONCURRENCY" \
    ${LIMIT:+--limit "$LIMIT"}

echo "finished: $(date -Iseconds)" >> "$RUN/job_info.txt"
