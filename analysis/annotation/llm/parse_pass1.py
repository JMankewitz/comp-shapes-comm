"""
Check pass-1 model output and turn it into two tables.

    python3 analysis/annotation/llm/parse_pass1.py \
        --items analysis/annotation/items/dev_items.csv \
        --responses analysis/annotation/llm/runs/dev_pass1/responses.jsonl \
        --out-prefix analysis/annotation/llm/runs/dev_pass1/pass1

Writes:
  <prefix>_items.csv     one row per item: status, counts, flags, problems
  <prefix>_entities.csv  one row per entity (items with status ok or check)

Status per item:
  ok       structure fine and every copied phrase found in the describer's text
  check    usable, with warnings (a phrase not copied exactly, case differs,
           taken from a partner line, flags that contradict the entity list)
  invalid  unusable: not JSON, wrong structure, broken ids, or cut off by
           the token limit
  missing  no successful response

Positions are not taken from the model: every copied phrase is searched for in
the transcript here, and its message index and character span are recorded
(first match; n_matches > 1 means the phrase occurs more than once).

Stdlib only.
"""

import argparse
import collections
import json
import sys

from common import read_csv, read_jsonl, transcript, write_csv

KINDS = {"object", "geometric", "property", "position"}
LOC_TYPES = {"position", "relation"}

ITEM_COLS = ["item_id", "item_type", "status", "n_entities", "n_negated", "chitchat",
             "no_shape_content", "problems", "finish_reason", "response_model", "raw"]
ENTITY_COLS = ["item_id", "item_type", "item_status", "entity_id", "name", "kind",
               "n_names", "names_json", "part_of", "negated", "n_locations",
               "location_texts", "location_types", "locations_json"]


def content_of(resp):
    choice = resp["choices"][0]
    return choice["message"].get("content") or "", choice.get("finish_reason")


def load_json(s):
    s = s.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else ""
        s = s.rsplit("```", 1)[0]
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        i, j = s.find("{"), s.rfind("}")
        if i == -1 or j <= i:
            raise
        return json.loads(s[i:j + 1])


def structure_errors(obj):
    """Hand-rolled check against schema_pass1.json plus id rules."""
    errs = []
    if not isinstance(obj, dict):
        return ["top level is not an object"]
    for k in ("entities", "chitchat", "no_shape_content"):
        if k not in obj:
            errs.append(f"missing {k}")
    if errs:
        return errs
    if not isinstance(obj["chitchat"], bool) or not isinstance(obj["no_shape_content"], bool):
        errs.append("chitchat / no_shape_content not true/false")
    ents = obj["entities"]
    if not isinstance(ents, list):
        return errs + ["entities is not a list"]
    ids = [e.get("id") if isinstance(e, dict) else None for e in ents]
    if len(set(ids)) != len(ids) or not all(isinstance(i, str) and i for i in ids):
        errs.append("entity ids missing or repeated")
    known = set(ids)
    for e in ents:
        if not isinstance(e, dict):
            errs.append("an entity is not an object")
            continue
        eid = e.get("id")
        names = e.get("names")
        if not isinstance(names, list) or not names:
            errs.append(f"{eid}: no names")
        else:
            for n in names:
                if not (isinstance(n, dict) and isinstance(n.get("text"), str) and n["text"].strip()
                        and n.get("kind") in KINDS):
                    errs.append(f"{eid}: a name lacks text or a valid kind")
        if e.get("part_of") is not None and (e["part_of"] not in known or e["part_of"] == eid):
            errs.append(f"{eid}: part_of points to {e['part_of']!r}")
        if not isinstance(e.get("negated"), bool):
            errs.append(f"{eid}: negated not true/false")
        locs = e.get("locations")
        if not isinstance(locs, list):
            errs.append(f"{eid}: locations not a list")
            continue
        for loc in locs:
            if not (isinstance(loc, dict) and isinstance(loc.get("text"), str) and loc["text"].strip()
                    and loc.get("type") in LOC_TYPES):
                errs.append(f"{eid}: a location lacks text or a valid type")
            elif loc["type"] == "relation" and (loc.get("relative_to") not in known
                                                or loc.get("relative_to") == eid):
                errs.append(f"{eid}: relation points to {loc.get('relative_to')!r}")
    # part_of must not loop
    parent = {e["id"]: e.get("part_of") for e in ents if isinstance(e, dict) and "id" in e}
    for start in parent:
        seen, cur = set(), start
        while cur is not None and cur in parent:
            if cur in seen:
                errs.append(f"part_of loops through {start}")
                break
            seen.add(cur)
            cur = parent[cur]
    return errs


def locate(phrase, lines):
    """Find a copied phrase in the transcript. Describer lines first."""
    for want, how in (("D", "exact"), ("D", "case"), ("P", "partner")):
        hits = []
        for label, msg, text in lines:
            if not label.startswith(want):
                continue
            hay, needle = (text, phrase) if how == "exact" else (text.lower(), phrase.lower())
            k = hay.find(needle)
            while k != -1:
                hits.append((msg, k))
                k = hay.find(needle, k + 1)
        if hits:
            msg, k = hits[0]
            return {"found": how, "msg": msg, "start": k, "end": k + len(phrase),
                    "n_matches": len(hits)}
    return {"found": "no", "msg": None, "start": None, "end": None, "n_matches": 0}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--items", required=True)
    ap.add_argument("--responses", required=True)
    ap.add_argument("--out-prefix", required=True)
    a = ap.parse_args()

    items = {r["item_id"]: r for r in read_csv(a.items)}
    latest = {}
    for rec in read_jsonl(a.responses):
        if rec.get("ok"):
            latest[rec["custom_id"]] = rec["response"]
    stray = set(latest) - set(items)
    if stray:
        print(f"note: {len(stray)} responses are for items not in {a.items}; ignored",
              file=sys.stderr)

    item_rows, ent_rows = [], []
    for iid, item in items.items():
        row = {"item_id": iid, "item_type": item["item_type"]}
        resp = latest.get(iid)
        if resp is None:
            item_rows.append({**row, "status": "missing"})
            continue
        problems, warnings = [], []
        try:
            content, finish = content_of(resp)
        except (KeyError, IndexError, TypeError):
            item_rows.append({**row, "status": "invalid", "problems": "no message in response",
                              "raw": json.dumps(resp)[:2000]})
            continue
        row.update(finish_reason=finish, response_model=resp.get("model", ""))
        if finish == "length":
            problems.append("stopped at the token limit")
        try:
            obj = load_json(content)
        except json.JSONDecodeError:
            obj = None
            problems.append("not JSON")
        if obj is not None:
            problems += structure_errors(obj)
        if problems:
            item_rows.append({**row, "status": "invalid", "problems": "; ".join(problems),
                              "raw": content[:2000]})
            continue

        lines = transcript(item)
        ents = obj["entities"]
        mine = []
        for e in ents:
            names = []
            for n in e["names"]:
                pos = locate(n["text"], lines)
                names.append({"text": n["text"], "kind": n["kind"], **pos})
                if pos["found"] != "exact":
                    warnings.append(f"{e['id']} name {n['text']!r}: {pos['found']}")
            locs = []
            for loc in e["locations"]:
                pos = locate(loc["text"], lines)
                locs.append({"text": loc["text"], "type": loc["type"],
                             "relative_to": loc.get("relative_to"), **pos})
                if pos["found"] != "exact":
                    warnings.append(f"{e['id']} location {loc['text']!r}: {pos['found']}")
                if loc["type"] == "position" and loc.get("relative_to") is not None:
                    warnings.append(f"{e['id']} position location has relative_to")
            mine.append({
                "item_id": iid, "item_type": item["item_type"], "entity_id": e["id"],
                "name": names[0]["text"], "kind": names[0]["kind"], "n_names": len(names),
                "names_json": json.dumps(names, ensure_ascii=False),
                "part_of": e["part_of"] or "", "negated": "TRUE" if e["negated"] else "FALSE",
                "n_locations": len(locs),
                "location_texts": " | ".join(x["text"] for x in locs),
                "location_types": " | ".join(x["type"] for x in locs),
                "locations_json": json.dumps(locs, ensure_ascii=False),
            })
        if obj["no_shape_content"] and ents:
            warnings.append("no_shape_content is true but entities were listed")
        if not obj["no_shape_content"] and not ents:
            warnings.append("no entities but no_shape_content is false")
        status = "check" if warnings else "ok"
        ent_rows += [{**r, "item_status": status} for r in mine]
        item_rows.append({**row, "status": status, "n_entities": len(ents),
                          "n_negated": sum(e["negated"] for e in ents),
                          "chitchat": "TRUE" if obj["chitchat"] else "FALSE",
                          "no_shape_content": "TRUE" if obj["no_shape_content"] else "FALSE",
                          "problems": "; ".join(warnings),
                          "raw": content[:2000] if warnings else ""})

    write_csv(a.out_prefix + "_items.csv", item_rows, ITEM_COLS)
    write_csv(a.out_prefix + "_entities.csv", ent_rows, ENTITY_COLS)
    c = collections.Counter(r["status"] for r in item_rows)
    print(f"{len(item_rows)} items: " + ", ".join(f"{k} {c[k]}" for k in
                                                  ("ok", "check", "invalid", "missing")))
    print(f"{len(ent_rows)} entities -> {a.out_prefix}_entities.csv")
    print(f"item table -> {a.out_prefix}_items.csv")


if __name__ == "__main__":
    main()
