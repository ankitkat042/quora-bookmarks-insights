"""Build the files that go into the repo from bookmarks.jsonl.

Usage: python3 -I publish.py RAW_EXPORT.json OUT_DIR [--omit omit.txt]

Writes:
  OUT_DIR/BOOKMARKS.md            index of every bookmark that is published
  OUT_DIR/answers/NNNN-NNNN.md    full text, 100 bookmarks per file
  OUT_DIR/data/bookmarks.jsonl    the same records as data

Rules:
  - bookmarks listed in the omit file are left out entirely;
  - answers whose author marked them "not for reproduction", paywalled previews and
    answers Quora flagged as plagiarised are listed with their link only, no text.
Prints a summary of what was published, linked only and left out.
"""
import collections
import json
import os
import re
import sys

PER_FILE = 100


def flags(raw_path):
    with open(raw_path) as f:
        raw = json.load(f)
    out = {}
    for page in raw.get("pages", []):
        conn = ((page.get("json", {}).get("data") or {}).get("viewer") or {}).get("entityBookmarksConnection")
        for e in (conn or {}).get("edges", []):
            co = (e.get("node") or {}).get("contentObject") or {}
            try:
                doc = json.loads(co.get("content") or "{}")
            except ValueError:
                doc = {}
            sensitive = any((s.get("modifiers") or {}).get("is_sensitive")
                            for sec in doc.get("sections", []) for s in sec.get("spans") or [])
            out[co.get("id")] = {
                "no_repro": bool(co.get("isNotForReproduction") or co.get("notForReproduction")),
                "plagiarism": str(co.get("moderationCollapseType") or "").startswith("plagiarism"),
                "sensitive_images": sensitive or bool(co.get("shouldBlurAllImages")),
            }
    return out


def read_omit(path):
    omit = {}
    if path and os.path.exists(path):
        for line in open(path):
            m = re.match(r"\s*(\d+)\s*(?:#\s*(.*))?$", line)
            if m:
                omit[int(m.group(1))] = (m.group(2) or "").strip()
    return omit


def link_only_reason(r, fl):
    if fl.get("no_repro"):
        return "author: not for reproduction"
    if r.get("preview_only"):
        return "paywalled on Quora"
    if fl.get("plagiarism"):
        return "flagged by Quora as plagiarised"
    return None


def cell(s):
    return (s or "").replace("|", "\\|").replace("\n", " ").strip()


def chunk_name(n):
    lo = (n - 1) // PER_FILE * PER_FILE + 1
    return "answers/%04d-%04d.md" % (lo, lo + PER_FILE - 1)


def main(argv):
    raw_path, out = argv[0], argv[1]
    omit = read_omit(argv[argv.index("--omit") + 1] if "--omit" in argv else None)
    fl = flags(raw_path)
    rows = [json.loads(line) for line in open(os.path.join(os.path.dirname(raw_path), "..", "bookmarks.jsonl"))]

    # Optional analysis: per-bookmark summary, kind, topics, claims (no quotes) and category.
    ana, cat_of, cat_name = {}, {}, {}
    if "--analysis" in argv:
        work = argv[argv.index("--analysis") + 1]
        for line in open(os.path.join(work, "extract.jsonl")):
            a = json.loads(line)
            if a["n"] not in omit:
                ana[a["n"]] = a
        cats_path = os.path.join(work, "categories.json")
        if os.path.exists(cats_path):
            cats = json.load(open(cats_path))
            cat_name = {c["id"]: c["name"] for c in cats["categories"]}
            cat_of = {int(n): v[0] for n, v in cats["assign"].items() if v}

    os.makedirs(os.path.join(out, "answers"), exist_ok=True)
    os.makedirs(os.path.join(out, "data"), exist_ok=True)
    published, chunks, stats = [], collections.defaultdict(list), collections.Counter()
    for r in rows:
        if r["n"] in omit:
            # Kept as a numbered placeholder so the numbering stays the same; nothing else.
            stats["redacted"] += 1
            published.append({"n": r["n"], "redacted": True})
            continue
        reason = link_only_reason(r, fl.get(r["id"], {}))
        rec = dict(r, text_status="link only: " + reason if reason else "full text")
        a = ana.get(r["n"])
        if a:
            rec.update(summary=a["summary"], kind=a["kind"], insight_value=a["insight_value"],
                       topics=a.get("topics") or [],
                       claims=[{"claim": c["claim"], "type": c.get("type")} for c in a.get("claims") or []],
                       category=cat_name.get(cat_of.get(r["n"]), cat_of.get(r["n"])))
        if reason:
            rec["text_md"] = ""
            rec["images"] = []
            stats["link only (%s)" % reason] += 1
        else:
            stats["full text"] += 1
            if fl.get(r["id"], {}).get("sensitive_images"):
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
                f.write('<a id="b%d"></a>\n\n## %d. %s\n\n' % (r["n"], r["n"], cell(r["question"]) or "(untitled post)"))
                f.write("_%s · %s · %s upvotes_ · [original on Quora](%s)\n\n" % (who, r["created"], r["upvotes"], r["url"]))
                if r.get("summary"):
                    f.write("> **Summary** (by the model%s): %s\n\n" % (
                        ", %s" % r["category"] if r.get("category") else "", r["summary"]))
                f.write((r["text_md"] or "_(no text)_") + "\n\n---\n\n")

    with open(os.path.join(out, "BOOKMARKS.md"), "w") as f:
        f.write("# All bookmarks (%d)\n\n" % (len(published) - stats["redacted"]))
        f.write("Numbered in the order Quora lists them: 1 is the most recently saved. "
                "Full text is under [answers/](answers/); a few are link only, as noted.\n\n")
        f.write("| # | Question | Author | Year | Upvotes | Category | Text |\n|---|---|---|---|---|---|---|\n")
        for r in published:
            if r.get("redacted"):
                f.write("| %d | *redacted* | | | | | |\n" % r["n"])
                continue
            if r["text_status"] == "full text":
                text = "[read](%s#b%d)" % (chunk_name(r["n"]), r["n"])
            else:
                text = r["text_status"].replace("link only: ", "link only (") + ")"
            f.write("| %d | [%s](%s) | %s | %s | %s | %s | %s |\n" % (
                r["n"], cell(r["question"]) or "(untitled post)", r["url"], cell(r["author"]),
                (r["created"] or "")[:4], r["upvotes"], cell(r.get("category")), text))

    print("published: %d of %d (%d redacted)" % (len(published) - stats["redacted"], len(rows), stats["redacted"]))
    for k, v in sorted(stats.items()):
        print("  %-48s %d" % (k, v))
    sizes = sorted(os.path.getsize(os.path.join(out, n)) for n in chunks)
    print("answer files: %d, largest %.0f KB | BOOKMARKS.md %.0f KB | data/bookmarks.jsonl %.1f MB" % (
        len(chunks), sizes[-1] / 1e3, os.path.getsize(os.path.join(out, "BOOKMARKS.md")) / 1e3,
        os.path.getsize(os.path.join(out, "data", "bookmarks.jsonl")) / 1e6))


if __name__ == "__main__":
    main(sys.argv[1:])
