"""
Send a request file to an OpenAI-compatible chat endpoint (for example a vLLM
server on the NLP cluster) and save every response.

    python3 analysis/annotation/llm/run_requests.py \
        --requests analysis/annotation/llm/runs/dev_pass1/requests.jsonl \
        --out analysis/annotation/llm/runs/dev_pass1/responses.jsonl \
        --base-url http://localhost:8000/v1 --model <served model name> \
        --schema analysis/annotation/llm/schema_pass1.json --limit 5

- Resumable: items that already have a successful response in --out are
  skipped, so the same command can be rerun after a crash.
- Each line of --out: {"custom_id", "ok", "response" | "error", "seconds",
  "attempts"}. Failed attempts are kept; the parser uses the last success.
- Every invocation writes <out>.run-<time>.json with the model, settings, and
  the request file's prompt and schema hashes.
- Structured output: --structured json_schema (OpenAI style, current vLLM),
  guided_json (older vLLM), or none. Anything else the server needs goes in
  --extra as JSON, e.g. --extra '{"chat_template_kwargs": {"thinking": false}}'.

Stdlib only.
"""

import argparse
import concurrent.futures as cf
import datetime
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

from common import read_jsonl, sha256_file


def post(url, body, headers, timeout):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--requests", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--base-url", required=True, help="e.g. http://localhost:8000/v1")
    ap.add_argument("--model", required=True, help="model name as the server knows it")
    ap.add_argument("--schema", help="JSON schema file for structured output")
    ap.add_argument("--structured", choices=["json_schema", "guided_json", "none"],
                    default="json_schema")
    ap.add_argument("--api-key-env", default="LLM_API_KEY",
                    help="environment variable holding an API key, if the server needs one")
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--extra", default="{}", help="JSON merged into every request body")
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--timeout", type=float, default=300)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--limit", type=int, help="send at most N not-yet-done requests")
    a = ap.parse_args()

    requests = read_jsonl(a.requests)
    done = set()
    if os.path.exists(a.out):
        done = {r["custom_id"] for r in read_jsonl(a.out) if r.get("ok")}
    todo = [r for r in requests if r["custom_id"] not in done]
    if a.limit:
        todo = todo[:a.limit]

    schema = None
    if a.structured != "none":
        if not a.schema:
            sys.exit("--structured needs --schema (or use --structured none)")
        with open(a.schema, encoding="utf-8") as f:
            schema = json.load(f)
    extra = json.loads(a.extra)

    headers = {"Content-Type": "application/json"}
    if os.environ.get(a.api_key_env):
        headers["Authorization"] = "Bearer " + os.environ[a.api_key_env]
    url = a.base_url.rstrip("/") + "/chat/completions"

    meta_path = a.requests + ".meta.json"
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    info = {
        "started": datetime.datetime.now().isoformat(timespec="seconds"),
        "requests_file": os.path.abspath(a.requests),
        "requests_sha256": sha256_file(a.requests),
        "requests_meta": json.load(open(meta_path)) if os.path.exists(meta_path) else None,
        "base_url": a.base_url, "model": a.model, "structured": a.structured,
        "schema_sha256": sha256_file(a.schema) if a.schema else None,
        "temperature": a.temperature, "seed": a.seed, "max_tokens": a.max_tokens,
        "extra": extra, "n_requests": len(requests), "n_already_done": len(done),
        "n_sent": len(todo),
    }

    lock = threading.Lock()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    out = open(a.out, "a", encoding="utf-8")
    counts = {"ok": 0, "failed": 0}

    def one(req):
        body = {"model": a.model, "messages": req["messages"],
                "temperature": a.temperature, "seed": a.seed, "max_tokens": a.max_tokens}
        if a.structured == "json_schema":
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "coding", "schema": schema}}
        elif a.structured == "guided_json":
            body["guided_json"] = schema
        body.update(extra)
        t0, err = time.time(), None
        for attempt in range(1, a.retries + 2):
            try:
                resp = post(url, body, headers, a.timeout)
                rec = {"custom_id": req["custom_id"], "ok": True, "response": resp}
                break
            except urllib.error.HTTPError as e:
                err = f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:500]}"
                if e.code < 500 and e.code != 429:  # a bad request won't improve on retry
                    rec ={"custom_id": req["custom_id"], "ok": False, "error": err}
                    break
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                err = f"{type(e).__name__}: {e}"
            if attempt <= a.retries:
                time.sleep(2 ** attempt)
        else:
            rec = {"custom_id": req["custom_id"], "ok": False, "error": err}
        rec["seconds"] = round(time.time() - t0, 2)
        rec["attempts"] = attempt
        with lock:
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
            counts["ok" if rec["ok"] else "failed"] += 1
            n = counts["ok"] + counts["failed"]
            if n % 25 == 0 or n == len(todo):
                print(f"  {n}/{len(todo)} sent  ({counts['failed']} failed)", flush=True)

    print(f"{len(requests)} requests, {len(done)} already done, sending {len(todo)}")
    with cf.ThreadPoolExecutor(max_workers=a.concurrency) as pool:
        list(pool.map(one, todo))
    out.close()

    info.update(finished=datetime.datetime.now().isoformat(timespec="seconds"), **counts)
    with open(f"{a.out}.run-{stamp}.json", "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    print(f"done: {counts['ok']} ok, {counts['failed']} failed -> {a.out}")
    if counts["failed"]:
        print("Rerun the same command to retry the failures.")


if __name__ == "__main__":
    main()
