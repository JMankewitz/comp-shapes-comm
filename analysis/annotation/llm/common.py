"""Shared helpers for the LLM coding pipeline. Stdlib only."""

import csv
import hashlib
import json


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, cols):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def flat(text):
    """Line breaks become spaces. Same length, so character positions found in
    the flattened text are also positions in the original message."""
    return text.replace("\r", " ").replace("\n", " ")


def transcript(item):
    """The lines the coder sees, as (label, msg_index, text).

    label is "D1", "D2", ... for the describer's messages and "P" for the
    partner's. msg_index is the position in the item's `messages` list (the same
    index the annotator app uses for chit-chat tokens); solo items have one line
    with msg_index 0.
    """
    if item["item_type"] == "game":
        lines, d = [], 0
        for i, m in enumerate(json.loads(item["messages"])):
            if m["role"] == "D":
                d += 1
                lines.append((f"D{d}", i, flat(m["text"])))
            else:
                lines.append(("P", i, flat(m["text"])))
        return lines
    return [("D1", 0, flat(item["text"]))]
