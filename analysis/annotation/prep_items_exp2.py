"""
Build Exp 2 item files for the annotation pipeline (llm/build_requests.py) and
the v0 coding app (v0/annotator.html).

Every eligible description becomes one ITEM:
  - game item: one training round, i.e. all chat in that round, with the
    director's messages being the description to code
  - solo item: one pre/post-test description

Two kinds of file come out, kept apart on purpose:

  <name>_items.csv     what the coder sees. Blinded: no condition, phase, game,
                       or player IDs. item_id is an opaque hash.
  <name>_manifest.csv  the key: item_id -> game, condition, phase, rotation,
                       sampling probability, ... Never load this into the app.

plus items_frame_manifest.csv, the manifest for EVERY eligible item (the
sampling frame), rewritten on each run.

Sampling:
  --n N                simple random sample of N items (or --n all)
  --n N --stratify     N split equally across item_type x condition strata
  sampling_prob is recorded per item either way, for design-based estimation.

Always excluded: whole lineages (game x target) used as worked examples in
v0/codebook_v0.md, since the coder or model has seen their answers. Add more with
--exclude (any CSV with an item_id column, e.g. a previous sample's manifest).

    python3 analysis/annotation/prep_items_exp2.py --name dev --n 100 --seed 1

Stdlib only.
"""

import argparse
import collections
import csv
import glob
import hashlib
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
DATA = os.path.join(REPO, "data", "processed_data", "exp_2")

# (last 6 chars of gameID, target image) for every lineage quoted in the
# codebook's worked examples or decision notes.
CODEBOOK_LINEAGES = [
    ("1TCVF9", "68_307.png"),
    ("59AF5H", "137_213.png"),
    ("QHWYV4", "322_244.png"),
    ("08RG1A", "235_38.png"),
    ("XMMXBD", "436_366.png"),
    ("GQFHBJ", "380_463.png"),
    ("1Q8XDP", "89_380.png"),
    ("RRFH3Q", "150_436.png"),
    ("3FRVKG", "181_465.png"),
    ("QHWYV4", "371_60.png"),   # example until revision 2; kept out anyway
    ("6PHQ8C", "465_433.png"),  # Batman, dev round; example from revision 3
    ("5KHNG3", "183_304.png"),
    ("N1TRXM", "183_24.png"),
]

ITEM_COLS = ["item_id", "item_type", "rotation", "target", "context",
             "messages", "history", "round_number", "text", "cut_off"]
MANIFEST_COLS = ["item_id", "item_type", "gameID", "roundID", "playerID",
                 "condition", "phase", "repNum", "trialNum", "order", "setId",
                 "target", "top", "bottom", "cell", "rotation", "cut_off"]
SAMPLE_COLS = ["sample_name", "sample_order", "stratum", "stratum_N",
               "stratum_n", "sampling_prob"]


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, cols):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def opaque_id(key):
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def basename(url):
    return url.rstrip("/").split("/")[-1]


def load(runs_glob):
    run_dirs = sorted(glob.glob(os.path.join(DATA, runs_glob, "")))
    if not run_dirs:
        sys.exit(f"no run folders match {runs_glob!r} under {DATA}")

    excluded = {r["gameID"] for r in read_csv(os.path.join(DATA, "excluded_games.csv"))}

    games = {}
    for d in run_dirs:
        for r in read_csv(os.path.join(d, "games.csv")):
            if r["contextStructure"] not in ("", "NA") and r["gameID"] not in excluded:
                games[r["gameID"]] = r

    rounds, chats, descs = [], collections.defaultdict(list), []
    for d in run_dirs:
        rounds += [r for r in read_csv(os.path.join(d, "rounds.csv"))
                   if r["phase"] == "training" and r["gameID"] in games]
        # File order within a round is chat order (00_preprocessing.R unnests
        # the round's chat array in sequence).
        for c in read_csv(os.path.join(d, "chats.csv")):
            chats[c["roundID"]].append(c)
        descs += [r for r in read_csv(os.path.join(d, "descriptions.csv"))
                  if r["gameID"] in games]
    return games, rounds, chats, descs


def build_items(games, rounds, chats, descs):
    """Return {item_id: (app_row, manifest_row)} for every eligible item."""
    items = {}

    # Director text per round, for histories.
    def director_text(rnd):
        return " / ".join(c["text"] for c in chats.get(rnd["roundID"], [])
                          if c["playerID"] == rnd["director"] and c["text"].strip())

    lineage = collections.defaultdict(list)
    for r in rounds:
        lineage[(r["gameID"], r["target"])].append(r)
    for v in lineage.values():
        v.sort(key=lambda r: int(r["repNum"]))

    for r in rounds:
        msgs = [{"role": "D" if c["playerID"] == r["director"] else "P",
                 "text": c["text"]}
                for c in chats.get(r["roundID"], []) if c["text"].strip()]
        if not any(m["role"] == "D" for m in msgs):
            continue
        g = games[r["gameID"]]
        rep = int(r["repNum"])
        history = [{"round": int(p["repNum"]) + 1,
                    "text": director_text(p) or "(no description sent)"}
                   for p in lineage[(r["gameID"], r["target"])]
                   if int(p["repNum"]) < rep]
        # The director's client shows the array reversed (Task.jsx).
        context = [basename(u) for u in json.loads(r["tangramURLs"])][::-1]
        target = basename(r["target"])
        iid = opaque_id("g|" + r["roundID"])
        top, bottom = target[:-4].split("_")
        items[iid] = (
            {"item_id": iid, "item_type": "game", "rotation": g["rotation"],
             "target": target, "context": json.dumps(context),
             "messages": json.dumps(msgs), "history": json.dumps(history),
             "round_number": rep + 1, "text": "", "cut_off": "FALSE"},
            {"item_id": iid, "item_type": "game", "gameID": r["gameID"],
             "roundID": r["roundID"], "playerID": r["director"],
             "condition": g["contextStructure"], "phase": "training",
             "repNum": rep, "trialNum": r["trialNum"], "order": "",
             "setId": r["setId"], "target": target, "top": top,
             "bottom": bottom, "cell": "", "rotation": g["rotation"],
             "cut_off": "FALSE"},
        )

    for d in descs:
        if not d["text"].strip():
            continue
        g = games[d["gameID"]]
        cut = "TRUE" if d["autoSubmitted"].upper() == "TRUE" else "FALSE"
        iid = opaque_id("|".join(["s", d["gameID"], d["playerID"], d["phase"], d["order"]]))
        items[iid] = (
            {"item_id": iid, "item_type": "solo", "rotation": g["rotation"],
             "target": d["image"], "context": "[]", "messages": "[]",
             "history": "[]", "round_number": "", "text": d["text"],
             "cut_off": cut},
            {"item_id": iid, "item_type": "solo", "gameID": d["gameID"],
             "roundID": "", "playerID": d["playerID"],
             "condition": g["contextStructure"], "phase": d["phase"],
             "repNum": "", "trialNum": "", "order": d["order"],
             "setId": d["setId"], "target": d["image"], "top": d["top"],
             "bottom": d["bottom"], "cell": d["cell"], "rotation": g["rotation"],
             "cut_off": cut},
        )
    return items


def codebook_exclusions(items):
    """item_ids of game items in the codebook's example lineages."""
    out = set()
    for suffix, target in CODEBOOK_LINEAGES:
        hits = {m["gameID"] for _, m in items.values()
                if m["item_type"] == "game" and m["gameID"].endswith(suffix)
                and m["target"] == target}
        if len(hits) > 1:
            sys.exit(f"codebook lineage {suffix}/{target} matches {len(hits)} games")
        if not hits:
            print(f"note: codebook lineage {suffix}/{target} not among eligible "
                  "games (excluded game?); nothing to drop")
        out |= {iid for iid, (_, m) in items.items()
                if m["item_type"] == "game" and m["gameID"] in hits
                and m["target"] == target}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True, help="sample name, e.g. dev or val1")
    ap.add_argument("--n", required=True, help="number of items, or 'all'")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--stratify", action="store_true",
                    help="equal n per item_type x condition stratum")
    ap.add_argument("--exclude", nargs="*", default=[],
                    help="CSVs with an item_id column to leave out")
    ap.add_argument("--runs", default="full_sample/*",
                    help="run folders under data/processed_data/exp_2")
    ap.add_argument("--out-dir", default=os.path.join(HERE, "items"))
    ap.add_argument("--force", action="store_true",
                    help="overwrite an existing sample of the same name")
    a = ap.parse_args()

    os.makedirs(a.out_dir, exist_ok=True)
    items_path = os.path.join(a.out_dir, f"{a.name}_items.csv")
    man_path = os.path.join(a.out_dir, f"{a.name}_manifest.csv")
    if not a.force and (os.path.exists(items_path) or os.path.exists(man_path)):
        sys.exit(f"{a.name} already exists in {a.out_dir}; labels may point at it. "
                 "Use a new --name, or --force.")

    items = build_items(*load(a.runs))
    write_csv(os.path.join(a.out_dir, "items_frame_manifest.csv"),
              [m for _, m in items.values()], MANIFEST_COLS)

    drop = codebook_exclusions(items)
    for path in a.exclude:
        drop |= {r["item_id"] for r in read_csv(path)}
    frame = {k: v for k, v in items.items() if k not in drop}

    strata = collections.defaultdict(list)
    for iid, (_, m) in sorted(frame.items()):
        key = f"{m['item_type']}|{m['condition']}" if a.stratify else "all"
        strata[key].append(iid)

    rng = random.Random(a.seed)
    chosen = []  # (iid, stratum, N, n)
    for key, ids in sorted(strata.items()):
        if a.n == "all":
            n = len(ids)
        elif a.stratify:
            n = min(int(a.n) // len(strata), len(ids))
        else:
            n = min(int(a.n), len(ids))
        for iid in rng.sample(ids, n):
            chosen.append((iid, key, len(ids), n))
    rng.shuffle(chosen)  # presentation order

    app_rows, man_rows = [], []
    for order, (iid, key, N, n) in enumerate(chosen, 1):
        app, man = frame[iid]
        app_rows.append(app)
        man_rows.append({**man, "sample_name": a.name, "sample_order": order,
                         "stratum": key, "stratum_N": N, "stratum_n": n,
                         "sampling_prob": f"{n / N:.6f}"})
    write_csv(items_path, app_rows, ITEM_COLS)
    write_csv(man_path, man_rows, MANIFEST_COLS + SAMPLE_COLS)

    by_type = collections.Counter(m["item_type"] for _, m in items.values())
    print(f"eligible items: {len(items)}  (game {by_type['game']}, solo {by_type['solo']})")
    print(f"excluded: {len(drop & set(items))} "
          f"(codebook lineages + {len(a.exclude)} exclude file(s))")
    print(f"sampled: {len(chosen)} -> {items_path}")
    for key in sorted(strata):
        got = sum(1 for c in chosen if c[1] == key)
        print(f"  {key:28s} {got:5d} of {len(strata[key])}")


if __name__ == "__main__":
    main()
