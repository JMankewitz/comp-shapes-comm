"""
Build pass-1 (text-only) requests from an items file made by
../prep_items_exp2.py.

One JSON line per item: {"custom_id": item_id, "messages": [system, user]}.
The model name and decoding settings are added by run_requests.py, so the same
request file can be sent to any model. A sidecar <out>.meta.json records the
prompt and schema hashes, so every run can be traced to the exact prompt.

    python3 analysis/annotation/llm/build_requests.py \
        --items analysis/annotation/items/dev_items.csv \
        --out analysis/annotation/llm/runs/dev_pass1/requests.jsonl

Pass 1 sees only the words: no image, no earlier rounds, no condition.
Stdlib only.
"""

import argparse
import datetime
import json
import os
import sys

from common import read_csv, sha256_file, transcript

HERE = os.path.dirname(os.path.abspath(__file__))
BUILDER_VERSION = "pass1-0.1"


def user_message(item):
    lines = [f"{label}: {text}" for label, _, text in transcript(item)]
    if item.get("cut_off", "").upper() == "TRUE":
        lines.append("(The describer ran out of time; the description stops here.)")
    return "Description:\n" + "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--items", required=True, help="*_items.csv from prep_items_exp2.py")
    ap.add_argument("--out", required=True, help="requests .jsonl to write")
    ap.add_argument("--prompt", default=os.path.join(HERE, "prompt_pass1.md"))
    ap.add_argument("--schema", default=os.path.join(HERE, "schema_pass1.json"))
    ap.add_argument("--limit", type=int, help="only the first N items (for trying things out)")
    ap.add_argument("--force", action="store_true", help="overwrite an existing request file")
    a = ap.parse_args()

    if os.path.exists(a.out) and not a.force:
        sys.exit(f"{a.out} exists; responses may point at it. Use a new path or --force.")
    rows = read_csv(a.items)
    if rows and ("condition" in rows[0] or "gameID" in rows[0]):
        sys.exit("This file has condition/game columns. Use the blinded *_items.csv, not a manifest.")
    if a.limit:
        rows = rows[:a.limit]

    with open(a.prompt, encoding="utf-8") as f:
        system = f.read().strip()

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps({
                "custom_id": r["item_id"],
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user_message(r)}],
            }, ensure_ascii=False) + "\n")

    meta = {
        "pass": 1,
        "builder_version": BUILDER_VERSION,
        "items_file": os.path.abspath(a.items),
        "items_sha256": sha256_file(a.items),
        "prompt_file": os.path.abspath(a.prompt),
        "prompt_sha256": sha256_file(a.prompt),
        "schema_file": os.path.abspath(a.schema),
        "schema_sha256": sha256_file(a.schema),
        "n_requests": len(rows),
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    with open(a.out + ".meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=1)
    print(f"{len(rows)} requests -> {a.out}")
    print(f"prompt sha256 {meta['prompt_sha256'][:12]}  schema sha256 {meta['schema_sha256'][:12]}")


if __name__ == "__main__":
    main()
