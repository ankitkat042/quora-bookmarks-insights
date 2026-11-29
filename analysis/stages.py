"""Deterministic steps between the LLM stages.

Usage: python3 -I analysis/stages.py COMMAND WORK_DIR [options]

Commands (WORK_DIR holds bookmarks.jsonl-derived files; see PLAN.md):
  gists     extract.jsonl -> gists.txt (one line per bookmark) and sample.txt (200, seeded)
  agree     categories.json + check.json -> agreement on the sample
  claims    extract.jsonl + categories.json -> claims-K.txt split into --parts groups
  pairs     findings-*.json -> pairs-K.txt for the support check, split into --parts
  score     findings + support labels (+ generic-check.json) -> findings-scored.json
  mergefix  fixup.jsonl (second, image pass) replaces records in extract.jsonl
"""
import collections
import glob
import json
import os
import random
import re
import sys

# The working dataset written by normalize.py; run from the repo root or set QB_DATASET.
SRC = os.environ.get("QB_DATASET", "bookmarks.jsonl")


def load_jsonl(path):
    return [json.loads(line) for line in open(path) if line.strip()]


def first_sentence(s, limit=200):
    s = re.split(r"(?<=[.!?])\s", s.strip(), maxsplit=1)[0]
    return s[:limit]


def bookmarks():
    return {r["n"]: r for r in load_jsonl(SRC)}


def question_ids(src):
    ids = {}
    for r in sorted(src.values(), key=lambda r: r["n"]):
        key = re.sub(r"\W+", " ", (r["question"] or "post %d" % r["n"]).lower()).strip()
        ids.setdefault(key, "q%d" % (len(ids) + 1))
    return {n: ids[re.sub(r"\W+", " ", (r["question"] or "post %d" % n).lower()).strip()] for n, r in src.items()}


def cmd_gists(work, args):
    ex = load_jsonl(os.path.join(work, "extract.jsonl"))
    lines = ["%d | %s | %s | %s | %s" % (r["n"], r["kind"], r["insight_value"], ", ".join(r.get("topics") or []),
                                         first_sentence(r["summary"])) for r in ex]
    open(os.path.join(work, "gists.txt"), "w").write("\n".join(lines) + "\n")
    rng = random.Random(42)
    sample = sorted(rng.sample(lines, 200), key=lambda l: int(l.split(" |")[0]))
    open(os.path.join(work, "sample.txt"), "w").write("\n".join(sample) + "\n")
    print("gists: %d lines, %.0f KB | sample: 200" % (len(lines), os.path.getsize(os.path.join(work, "gists.txt")) / 1e3))


def cmd_agree(work, args):
    cats = json.load(open(os.path.join(work, "categories.json")))
    check = json.load(open(os.path.join(work, "check.json")))["assign"]
    same = sum(1 for n, c in check.items() if c == (cats["assign"].get(str(n)) or [None])[0])
    either = sum(1 for n, c in check.items() if c in (cats["assign"].get(str(n)) or []))
    print("sample %d | same primary: %d (%.0f%%) | matches primary or secondary: %d (%.0f%%)" % (
        len(check), same, 100 * same / len(check), either, 100 * either / len(check)))
    counts = collections.Counter(v[0] for v in cats["assign"].values())
    print("assigned: %d | categories: %s" % (len(cats["assign"]), dict(counts.most_common())))


def cmd_claims(work, args):
    parts = int(args[args.index("--parts") + 1]) if "--parts" in args else 4
    src = bookmarks()
    qid = question_ids(src)
    ex = {r["n"]: r for r in load_jsonl(os.path.join(work, "extract.jsonl"))}
    cats = json.load(open(os.path.join(work, "categories.json")))
    by_cat = collections.defaultdict(list)
    for n, r in ex.items():
        if r["insight_value"] == "none":
            continue
        cat = (cats["assign"].get(str(n)) or ["misc"])[0]
        for c in r["claims"]:
            by_cat[cat].append("%d | %s | %s | %s | %s | %s" % (
                n, src[n]["author"], qid[n], r.get("in_field"), c.get("type"), c["claim"]))
    # Pack whole categories into parts of similar size.
    groups = [[] for _ in range(parts)]
    for cat, lines in sorted(by_cat.items(), key=lambda kv: -len(kv[1])):
        g = min(groups, key=lambda g: sum(len(l) for _, l in g))
        g.append((cat, lines))
    for i, g in enumerate(groups, 1):
        with open(os.path.join(work, "claims-%d.txt" % i), "w") as f:
            for cat, lines in g:
                f.write("# category: %s (%d claims)\n%s\n\n" % (cat, len(lines), "\n".join(lines)))
        print("claims-%d.txt: %s" % (i, ", ".join("%s=%d" % (c, len(l)) for c, l in g)))
    print("total claims: %d" % sum(len(l) for l in by_cat.values()))


def load_findings(work):
    out = []
    for f in json.load(open(os.path.join(work, "findings-merged.json")))["findings"]:
        f["id"] = "F%d" % (len(out) + 1)
        f.pop("claim_types", None)  # recounted from the data in `score`
        out.append(f)
    return out


def cmd_pairs(work, args):
    parts = int(args[args.index("--parts") + 1]) if "--parts" in args else 3
    ex = {r["n"]: r for r in load_jsonl(os.path.join(work, "extract.jsonl"))}
    findings = load_findings(work)
    json.dump(findings, open(os.path.join(work, "findings-all.json"), "w"), indent=1)
    blocks = []
    for f in findings:
        for n in sorted(set(f["support"])):
            r = ex.get(n)
            if not r:
                continue
            claims = "; ".join(c["claim"] for c in r["claims"]) or "(none)"
            blocks.append("pair %s-%d\nfinding: %s\nrule: %s\nanswer summary: %s\nanswer claims: %s\n" % (
                f["id"], n, f["title"], f["rule"], r["summary"], claims))
    random.Random(7).shuffle(blocks)
    size = -(-len(blocks) // parts)
    for i in range(parts):
        open(os.path.join(work, "pairs-%d.txt" % (i + 1)), "w").write("\n".join(blocks[i * size:(i + 1) * size]))
    print("findings: %d | pairs: %d in %d files" % (len(findings), len(blocks), parts))


def read_omit(work):
    path = os.path.join(os.path.dirname(os.path.abspath(SRC)), "omit.txt")
    if not os.path.exists(path):
        return set()
    return {int(m.group(1)) for line in open(path) for m in [re.match(r"\s*(\d+)", line)] if m}


def cmd_score(work, args):
    """Support counts use only answers the independent check labelled `supports`;
    `partly` answers are listed but not counted. Each author counts once, each Anonymous
    answer as its own author. Votes are never used."""
    src = bookmarks()
    qid = question_ids(src)
    omit = read_omit(work)
    ex = {r["n"]: r for r in load_jsonl(os.path.join(work, "extract.jsonl")) if r["n"] not in omit}
    findings = json.load(open(os.path.join(work, "findings-all.json")))
    labels = {}
    for path in glob.glob(os.path.join(work, "support-*.json")):
        labels.update(json.load(open(path))["labels"])
    gpath = os.path.join(work, "generic-check.json")
    generic = json.load(open(gpath))["labels"] if os.path.exists(gpath) else {}

    def author(n):
        return src[n]["author"] if src[n]["author"] != "Anonymous" else "anon-%d" % n

    for f in findings:
        sup = sorted({n for n in f["support"] if n in ex})
        lab = {n: labels.get("%s-%d" % (f["id"], n)) for n in sup}
        full = [n for n in sup if lab[n] == "supports"]
        authors = collections.Counter(author(n) for n in full)
        top = authors.most_common(1)[0] if authors else None
        g = generic.get(f["id"], {})
        f.update(
            support_checked=full,
            partly=[n for n in sup if lab[n] == "partly"],
            dropped=[n for n in sup if lab[n] == "no"],
            unlabelled=[n for n in sup if lab[n] is None],
            against=[n for n in f.get("against", []) if n in ex],
            labels=collections.Counter(lab.values()),
            authors=len(authors),
            questions=len({qid[n] for n in full}),
            top_author=top if top and top[1] > 1 else None,
            top_author_share=round(top[1] / len(full), 2) if top and top[1] > 1 else None,
            in_field=sum(1 for n in full if ex[n].get("in_field") is True),
            # claim types of the supporting answers, each answer counted once per type
            claim_types=collections.Counter(t for n in full for t in {c.get("type") for c in ex[n]["claims"]}),
            strength="strong" if len(authors) >= 8 and len({qid[n] for n in full}) >= 5 else
                     "moderate" if len(authors) >= 3 else "weak",
            generic_by_writer=bool(f.get("generic")),
            generic_check=g.get("label"),
            baseline=g.get("baseline"),
            adds=g.get("adds"),
            generic=(g.get("label") == "generic") if g else bool(f.get("generic")),
        )
    json.dump(findings, open(os.path.join(work, "findings-scored.json"), "w"), indent=1, default=list)
    tot = collections.Counter()
    for f in findings:
        tot.update(f["labels"])
    print("findings: %d | strength: %s | generic check: %s | labels: %s" % (
        len(findings), dict(collections.Counter(f["strength"] for f in findings)),
        dict(collections.Counter(f["generic_check"] for f in findings)), dict(tot)))


def cmd_mergefix(work, args):
    """Replace first-pass extraction records with the second (image) pass."""
    keep = {"n", "summary", "kind", "insight_value", "topics", "claims", "in_field", "time_sensitive",
            "partial", "images_viewed", "image_essential", "image_note"}
    main = {r["n"]: r for r in load_jsonl(os.path.join(work, "extract.jsonl"))}
    fix = load_jsonl(os.path.join(work, "fixup.jsonl"))
    for r in fix:
        main[r["n"]] = {k: v for k, v in r.items() if k in keep}
    with open(os.path.join(work, "extract.jsonl"), "w") as f:
        for n in sorted(main):
            f.write(json.dumps(main[n], ensure_ascii=False) + "\n")
    print("replaced %d records" % len(fix))


if __name__ == "__main__":
    command, work = sys.argv[1], sys.argv[2]
    globals()["cmd_" + command](work, sys.argv[3:])
