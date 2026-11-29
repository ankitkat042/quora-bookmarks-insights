"""Build the files that go into the repo from the dataset normalize.py wrote.

Usage: python3 -I publish.py DATASET.jsonl OUT_DIR [--omit omit.txt] [--analysis WORK_DIR]

Writes:
  OUT_DIR/BOOKMARKS.md            index of every bookmark (redacted ones as a numbered placeholder)
  OUT_DIR/answers/NNNN-NNNN.md    full text, 100 bookmarks per file (directory rebuilt each run)
  OUT_DIR/data/bookmarks.jsonl    the same records as data

Rules (from Quora's own flags, which normalize.py carries over from a shared answer):
  - bookmarks in the omit file: number kept, everything else removed;
  - "not for reproduction", paywalled or flagged as plagiarised: link and metadata only;
  - images Quora marks sensitive or blurred: shown as links, not embedded.
With --analysis, adds the model-written summary, kind, topics, claims (no quotes) and category.
"""
import collections
import json
import os
import re
import shutil
import sys

PER_FILE = 100
LINK_ONLY = [("not_for_reproduction", "author: not for reproduction"),
             ("paywalled", "paywalled on Quora"),
             ("plagiarism", "flagged by Quora as plagiarised")]


def read_omit(path):
    omit = {}
    if path and os.path.exists(path):
        for line in open(path):
            m = re.match(r"\s*(\d+)\s*(?:#\s*(.*))?$", line)
            if m:
                omit[int(m.group(1))] = (m.group(2) or "").strip()
    return omit


def cell(s):
    return (s or "").replace("|", "\\|").replace("\n", " ").strip()


def chunk_name(n):
    lo = (n - 1) // PER_FILE * PER_FILE + 1
    return "answers/%04d-%04d.md" % (lo, lo + PER_FILE - 1)


def load_analysis(work, omit):
    ana, cat_of, cat_name = {}, {}, {}
    for line in open(os.path.join(work, "extract.jsonl")):
        a = json.loads(line)
        if a["n"] not in omit:
            ana[a["n"]] = a
    path = os.path.join(work, "categories.json")
    if os.path.exists(path):
        cats = json.load(open(path))
        cat_name = {c["id"]: c["name"] for c in cats["categories"]}
        cat_of = {int(n): v[0] for n, v in cats["assign"].items() if v and int(n) not in omit}
    return ana, cat_of, cat_name


def main(argv):
    dataset, out = argv[0], argv[1]
    omit = read_omit(argv[argv.index("--omit") + 1] if "--omit" in argv else None)
    ana, cat_of, cat_name = load_analysis(argv[argv.index("--analysis") + 1], omit) if "--analysis" in argv else ({}, {}, {})
    rows = [json.loads(line) for line in open(dataset)]

    shutil.rmtree(os.path.join(out, "answers"), ignore_errors=True)
    os.makedirs(os.path.join(out, "answers"))
    os.makedirs(os.path.join(out, "data"), exist_ok=True)
    published, chunks, stats = [], collections.defaultdict(list), collections.Counter()
    for r in rows:
        if r["n"] in omit:
            stats["redacted"] += 1
            published.append({"n": r["n"], "redacted": True})
            continue
        flags = set(r.get("flags") or [])
        reason = next((label for flag, label in LINK_ONLY if flag in flags), None)
        rec = dict(r, text_status="link only: " + reason if reason else "full text")
        a = ana.get(r["n"])
        if a:
            rec.update(summary=a["summary"], kind=a["kind"], insight_value=a["insight_value"],
                       topics=a.get("topics") or [],
                       claims=[{"claim": c["claim"], "type": c.get("type")} for c in a.get("claims") or []],
                       category=cat_name.get(cat_of.get(r["n"]), cat_of.get(r["n"])))
        if reason:
            rec["text_md"], rec["images"] = "", []
            stats["link only (%s)" % reason] += 1
        else:
            stats["full text"] += 1
            if "sensitive_images" in flags:
                # GitHub would render these unblurred: show a link instead of the image.
                rec["text_md"] = re.sub(r"!\[(image \d+)\]\(([^)]*)\)", r"[\1, marked sensitive by Quora](\2)", rec["text_md"])
                stats["  of which images shown as links (sensitive)"] += 1
            chunks[chunk_name(r["n"])].append(rec)
        published.append(rec)

    with open(os.path.join(out, "data", "bookmarks.jsonl"), "w") as f:
        for rec in published:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    for name, recs in chunks.items():
        with open(os.path.join(out, name), "w") as f:
            f.write("# Bookmarks %s\n\n[Back to the index](../BOOKMARKS.md)\n\n" % name[8:-3])
            for r in recs:
                who = r["author"] + (", " + r["credential"] if r["credential"] else "")
                if r.get("shared_by"):
                    who += "; shared in a Space by " + r["shared_by"]
                f.write('<a id="b%d"></a>\n\n## %d. %s\n\n' % (r["n"], r["n"], cell(r["question"]) or "(untitled post)"))
                f.write("_%s · %s · %s upvotes_ · [original on Quora](%s)\n\n" % (who, r["created"], r["upvotes"], r["url"]))
                if r.get("summary"):
                    f.write("> **Summary** (by the model%s): %s\n\n" % (
                        ", %s" % r["category"] if r.get("category") else "", r["summary"]))
                f.write((r["text_md"] or "_(no text)_") + "\n\n---\n\n")

    shown = len(published) - stats["redacted"]
    with open(os.path.join(out, "BOOKMARKS.md"), "w") as f:
        f.write("# All bookmarks (%d)\n\n" % shown)
        f.write("Numbered in the order Quora lists them: 1 is the most recently saved. The question links "
                "to the full text in [answers/](answers/) with its summary; entries marked *link only* "
                "go straight to Quora (see the README for why).\n\n")
        f.write("| # | Question | Author | Year | Category |\n|---|---|---|---|---|\n")
        for r in published:
            if r.get("redacted"):
                f.write("| %d | *redacted* | | | |\n" % r["n"])
                continue
            q = cell(r["question"]) or "(untitled post)"
            if r["text_status"] == "full text":
                link = "[%s](%s#b%d)" % (q, chunk_name(r["n"]), r["n"])
            else:
                link = "[%s](%s) *link only*" % (q, r["url"])
            f.write("| %d | %s | %s | %s | %s |\n" % (
                r["n"], link, cell(r["author"]), (r["created"] or "")[:4], cell(r.get("category"))))

    print("published: %d of %d (%d redacted)" % (shown, len(rows), stats["redacted"]))
    for k, v in sorted(stats.items()):
        print("  %-48s %d" % (k, v))
    sizes = sorted(os.path.getsize(os.path.join(out, n)) for n in chunks) or [0]
    print("answer files: %d, largest %.0f KB | BOOKMARKS.md %.0f KB | data/bookmarks.jsonl %.1f MB" % (
        len(chunks), sizes[-1] / 1e3, os.path.getsize(os.path.join(out, "BOOKMARKS.md")) / 1e3,
        os.path.getsize(os.path.join(out, "data", "bookmarks.jsonl")) / 1e6))


if __name__ == "__main__":
    main(sys.argv[1:])
