#!/bin/bash
# Pass 1 inside ONE nlprun GPU job: start a vLLM server on the job's own node,
# send the run's requests to it, then shut it down. Nothing listens outside the
# job, so no port forwarding is needed.
#
# Run from the project dir, through nlprun (see CLUSTER.md in this folder):
#
#   nlprun -q sphinx -g 1 -r 100G -c 8 -p standard -a compshapes-vllm \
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
#   PRESET      model-specific server settings; "deepseek-v41" for
#               DeepSeek-V4.1-Flash (flags from the vLLM recipe, text only)
#   VLLM_ARGS   any further flags for `vllm serve`, space-separated
#   WAIT_MIN    minutes to wait for the server to load (default 60)
#
# DeepSeek-V4.1-Flash on 4 x H200 (sphinx10/11; on sphinx9's H100s use
# -m sphinx9 -g 8 TP=8). Post in #sphinxes first.
#
#   nlprun -q sphinx -m sphinx10 -g 4 -r 400G -c 32 -p standard -a compshapes-vllm \
#     'cd /nlp/scr/jmank/comp-shapes && PRESET=deepseek-v41 TP=4 MODEL=deepseek-ai/DeepSeek-V4.1-Flash-1017 RUN=... LIMIT=5 bash analysis/annotation/llm/run_pass1_job.sh'

set -euo pipefail

: "${MODEL:?set MODEL}"
: "${RUN:?set RUN}"
TP=${TP:-1}
LIMIT=${LIMIT:-}
PRESET=${PRESET:-}
VLLM_ARGS=${VLLM_ARGS:-}
WAIT_MIN=${WAIT_MIN:-60}
STRUCTURED=${STRUCTURED:-json_schema}
MAX_LEN=${MAX_LEN:-8192}
MAX_TOKENS=${MAX_TOKENS:-2048}
CONCURRENCY=${CONCURRENCY:-16}
LLM=analysis/annotation/llm

case "$PRESET" in
    "")
        # Qwen3 and most models: switch "thinking" off per request.
        EXTRA=${EXTRA:-'{"chat_template_kwargs": {"enable_thinking": false}}'}
        ;;
    deepseek-v41)
        # https://recipes.vllm.ai/deepseek-ai/DeepSeek-V4.1-Flash (H100/H200).
        # Needs vLLM >= 0.31.0. The Engram memory (~183 GiB) is kept in host
        # RAM, so ask nlprun for plenty (-r). --language-model-only skips the
        # image encoder: pass 1 is text only. Thinking is ON unless switched off.
        export VLLM_ENGINE_READY_TIMEOUT_S=${VLLM_ENGINE_READY_TIMEOUT_S:-7200}
        export VLLM_USE_V2_MODEL_RUNNER=${VLLM_USE_V2_MODEL_RUNNER:-1}
        export PYTORCH_CUDA_ALLOC_CONF=${PYTORCH_CUDA_ALLOC_CONF:-expandable_segments:True}
        export VLLM_USE_RUST_FRONTEND=${VLLM_USE_RUST_FRONTEND:-1}
        VLLM_ARGS="--tokenizer-mode deepseek_v41 --engram-config {\"cpu_offload\":true} --reasoning-parser deepseek_v41 --language-model-only $VLLM_ARGS"
        EXTRA=${EXTRA:-'{"chat_template_kwargs": {"thinking": false}}'}
        if [ "$WAIT_MIN" -lt 120 ]; then WAIT_MIN=120; fi
        ;;
    *)
        echo "Unknown PRESET '$PRESET' (known: deepseek-v41)"; exit 1 ;;
esac

if [ ! -f "$RUN/requests.jsonl" ]; then
    echo "No $RUN/requests.jsonl. Build it on the laptop and rsync the run folder up first."
    exit 1
fi
if [ -z "${HF_HOME:-}" ]; then
    echo "HF_HOME is empty: ~/.bashrc was not sourced. Weights would go to your home quota. Stopping."
    exit 1
fi

# Use only weights already downloaded (on scdt) into HF_HOME; never contact
# the Hugging Face website from the GPU job. Without this, vLLM checks the
# website even for cached models, and an expired saved login token makes
# that check fail (401) for public models too. Offline also means the run
# can't silently pick up a newer upload of the model.
export HF_HUB_OFFLINE=${HF_HUB_OFFLINE:-1}

# A port unlikely to collide with another user's server on the same node.
PORT=$((20000 + RANDOM % 20000))
LOG="$RUN/vllm_server.log"

# Record what this run used, for the freeze record.
{
    echo "host: $(hostname)"
    echo "started: $(date -Iseconds)"
    echo "model: $MODEL"
    # The exact weights revision, when MODEL is a Hugging Face id in HF_HOME.
    REF="$HF_HOME/hub/models--${MODEL//\//--}/refs/main"
    [ -f "$REF" ] && echo "model_revision: $(cat "$REF")"
    echo "tensor_parallel: $TP"
    echo "hf_hub_offline: $HF_HUB_OFFLINE"
    echo "preset: ${PRESET:-none}"
    echo "vllm_args: $VLLM_ARGS"
    echo "extra: $EXTRA"
    echo "vllm: $(python -c 'import vllm; print(vllm.__version__)')"
    nvidia-smi --query-gpu=name,memory.total --format=csv,noheader | sed 's/^/gpu: /'
} > "$RUN/job_info.txt"
cat "$RUN/job_info.txt"

vllm serve "$MODEL" --host 127.0.0.1 --port "$PORT" \
    --tensor-parallel-size "$TP" --max-model-len "$MAX_LEN" --seed 0 \
    $VLLM_ARGS > "$LOG" 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null || true' EXIT

echo "waiting up to $WAIT_MIN min for vLLM on port $PORT (log: $LOG) ..."
if ! python - "$PORT" "$SERVER" "$WAIT_MIN" <<'EOF'
import os, sys, time, urllib.request
port, pid, wait_min = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
for _ in range(wait_min * 6):             # checks every 10 s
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
print(f"vLLM not ready after {wait_min} min"); sys.exit(1)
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
