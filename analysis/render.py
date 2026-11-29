"""Render the analysis into markdown pages for the repo.

Usage: python3 -I analysis/render.py WORK_DIR OUT_DIR OMIT.txt

Reads WORK_DIR/extract.jsonl, categories.json, findings-scored.json and bookmarks.jsonl,
and writes OUT_DIR/CATEGORIES.md, INSIGHTS.md, INTERESTS_OVER_TIME.md, ENTERTAINMENT.md.
Redacted bookmarks (OMIT.txt) are never rendered, even if present in the inputs.
Summaries are the extraction model's own words; no answer text is quoted.
"""
import collections
import json
import os
import re
import sys

PER_FILE = 100


def anchor(n):
    lo = (n - 1) // PER_FILE * PER_FILE + 1
    return "answers/%04d-%04d.md#b%d" % (lo, lo + PER_FILE - 1, n)


def main(argv):
    work, out, omit_path = argv[:3]
    omit = {int(m.group(1)) for line in open(omit_path) for m in [re.match(r"\s*(\d+)", line)] if m}
    src = {}
    for line in open("bookmarks.jsonl"):
        r = json.loads(line)
        src[r["n"]] = r
    ex = {}
    for line in open(os.path.join(work, "extract.jsonl")):
        r = json.loads(line)
        if r["n"] not in omit:
            ex[r["n"]] = r
    cats = json.load(open(os.path.join(work, "categories.json")))
    cat_name = {c["id"]: c["name"] for c in cats["categories"]}
    primary = {int(n): v[0] for n, v in cats["assign"].items() if int(n) in ex and v}
    findings = json.load(open(os.path.join(work, "findings-scored.json")))
    # Bookmarks whose full text is in the repo link to it; link-only ones link to Quora.
    published = os.path.join(out, "data", "bookmarks.jsonl")
    full_text = {r["n"] for r in map(json.loads, open(published))
                 if r.get("text_status") == "full text"} if os.path.exists(published) else set(ex)

    def link(n):
        r = src[n]
        q = (r["question"] or "(untitled post)").replace("|", "/")
        return "[%s](%s)" % (q, anchor(n) if n in full_text else r["url"])

    def gist(n):
        return re.split(r"(?<=[.!?])\s", ex[n]["summary"].strip(), maxsplit=1)[0]

    # CATEGORIES.md
    by_cat = collections.defaultdict(list)
    for n, c in primary.items():
        by_cat[c].append(n)
    order = sorted(by_cat, key=lambda c: -len(by_cat[c]))
    with open(os.path.join(out, "CATEGORIES.md"), "w") as f:
        f.write("# Categories\n\n%d bookmarks in %d categories. Each bookmark is in one category; "
                "the one-line summaries are written by the model, not quoted.\n\n" % (len(primary), len(order)))
        f.write("| Category | Bookmarks | What goes here |\n|---|---|---|\n")
        rule = {c["id"]: c["rule"] for c in cats["categories"]}
        for c in order:
            f.write("| [%s](#%s) | %d | %s |\n" % (cat_name.get(c, c), c, len(by_cat[c]), rule.get(c, "")))
        for c in order:
            f.write('\n<a id="%s"></a>\n\n## %s (%d)\n\n' % (c, cat_name.get(c, c), len(by_cat[c])))
            for n in sorted(by_cat[c]):
                f.write("- **%d** %s: %s\n" % (n, link(n), gist(n)))

    # INSIGHTS.md
    rank = {"strong": 0, "moderate": 1, "weak": 2}
    keep = [x for x in findings if x["support_checked"]]
    keep.sort(key=lambda x: (x.get("generic", False), rank[x["strength"]], -x["authors"]))
    specific = [x for x in keep if not x.get("generic")]
    generic = [x for x in keep if x.get("generic")]
    with open(os.path.join(out, "INSIGHTS.md"), "w") as f:
        f.write("# Insights\n\nIdeas that several different authors arrived at independently. "
                "Support counts only answers an independent check confirmed; each author counts once, "
                "and votes are never used as weight. See [PLAN.md](PLAN.md) for the method.\n\n")
        f.write("Strength: **strong** = 8+ authors across 5+ different questions; **moderate** = 3+ authors; "
                "**weak** = fewer.\n\n")

        def block(x):
            sup = x["support_checked"]
            f.write("### %s\n\n%s\n\n" % (x["title"], x["statement"]))
            f.write("_%s · %d authors · %d questions · top author %s (%d%%) · %d writing in their own field · %s_\n\n" % (
                x["strength"], x["authors"], x["questions"], x["top_author"][0] if x["top_author"] else "-",
                round(100 * (x["top_author_share"] or 0)), x["in_field"], cat_name.get(x.get("category"), x.get("category", ""))))
            f.write("Supported by: %s\n\n" % ", ".join("[%d](%s)" % (n, anchor(n) if n in full_text else src[n]["url"]) for n in sup))
            against = [n for n in x.get("against", []) if n in ex]
            if against:
                f.write("Disagreeing: %s\n\n" % ", ".join("[%d](%s)" % (n, anchor(n) if n in full_text else src[n]["url"]) for n in against))

        f.write("## Findings (%d)\n\n" % len(specific))
        for x in specific:
            block(x)
        if generic:
            f.write("## Common but generic (%d)\n\nWidely repeated, but they add nothing beyond the usual "
                    "advice.\n\n" % len(generic))
            for x in generic:
                block(x)

    # INTERESTS_OVER_TIME.md
    step = 200
    ns = sorted(primary)
    blocks = [ns[i:i + step] for i in range(0, len(ns), step)]
    top = order[:10]
    with open(os.path.join(out, "INTERESTS_OVER_TIME.md"), "w") as f:
        f.write("# Interests over time\n\nQuora lists bookmarks newest first, so the bookmark number is a rough "
                "timeline: block 1 is what was saved most recently. Exact save dates are not available. "
                "Each cell is the share of that block, in percent.\n\n")
        f.write("| Bookmarks | Newest answer in block | %s |\n|%s\n" % (" | ".join(cat_name.get(c, c) for c in top), "---|" * (len(top) + 2)))
        for b in blocks:
            cnt = collections.Counter(primary[n] for n in b)
            newest = max((src[n]["created"] or "") for n in b)[:7]
            f.write("| %d-%d | %s | %s |\n" % (b[0], b[-1], newest, " | ".join("%d" % round(100 * cnt[c] / len(b)) for c in top)))

    # ENTERTAINMENT.md
    fun = [n for n, r in ex.items() if r["insight_value"] == "none" and r["kind"] in ("humour", "fandom", "pictures")]
    tags = collections.Counter(t for n in fun for t in ex[n].get("topics") or [])
    with open(os.path.join(out, "ENTERTAINMENT.md"), "w") as f:
        f.write("# Just for fun\n\n%d bookmarks saved for fun: jokes, fandom and picture threads. "
                "No insights are drawn from these.\n\n" % len(fun))
        kinds = collections.Counter(ex[n]["kind"] for n in fun)
        f.write("By kind: %s.\n\nMost common topics: %s.\n\n" % (
            ", ".join("%s %d" % kv for kv in kinds.most_common()),
            ", ".join("%s (%d)" % kv for kv in tags.most_common(25))))
        for kind in ("fandom", "humour", "pictures"):
            items = sorted(n for n in fun if ex[n]["kind"] == kind)
            f.write("## %s (%d)\n\n" % (kind.capitalize(), len(items)))
            for n in items:
                f.write("- **%d** %s: %s\n" % (n, link(n), gist(n)))
            f.write("\n")
    print("CATEGORIES: %d categories | INSIGHTS: %d findings + %d generic | ENTERTAINMENT: %d | time blocks: %d" % (
        len(order), len(specific), len(generic), len(fun), len(blocks)))


if __name__ == "__main__":
    main(sys.argv[1:])
