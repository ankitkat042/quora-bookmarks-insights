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
import shutil
import sys

PER_FILE = 100


def anchor(n):
    lo = (n - 1) // PER_FILE * PER_FILE + 1
    return "answers/%04d-%04d.md#b%d" % (lo, lo + PER_FILE - 1, n)


def main(argv):
    work, out, omit_path = argv[:3]
    omit = {int(m.group(1)) for line in open(omit_path) for m in [re.match(r"\s*(\d+)", line)] if m}
    src = {}
    for line in open(os.environ.get("QB_DATASET", "bookmarks.jsonl")):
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

    def link(n, prefix=""):
        r = src[n]
        q = (r["question"] or "(untitled post)").replace("|", "/")
        return "[%s](%s)" % (q, prefix + anchor(n) if n in full_text else r["url"])

    def gist(n):
        return re.split(r"(?<=[.!?])\s", ex[n]["summary"].strip(), maxsplit=1)[0]

    # CATEGORIES.md (index) + categories/<id>.md (one page each, so GitHub renders them)
    by_cat = collections.defaultdict(list)
    for n, c in primary.items():
        by_cat[c].append(n)
    order = sorted(by_cat, key=lambda c: -len(by_cat[c]))
    rule = {c["id"]: c["rule"] for c in cats["categories"]}
    shutil.rmtree(os.path.join(out, "categories"), ignore_errors=True)
    os.makedirs(os.path.join(out, "categories"))
    with open(os.path.join(out, "CATEGORIES.md"), "w") as f:
        f.write("# Categories\n\n%d bookmarks in %d categories. Each bookmark is in one category. "
                "An independent check sorted 200 random bookmarks using only these rules and agreed on 88%%.\n\n"
                % (len(primary), len(order)))
        f.write("| Category | Bookmarks | What goes here |\n|---|---|---|\n")
        for c in order:
            f.write("| [%s](categories/%s.md) | %d | %s |\n" % (cat_name.get(c, c), c, len(by_cat[c]), rule.get(c, "")))
    for c in order:
        with open(os.path.join(out, "categories", c + ".md"), "w") as f:
            f.write("# %s (%d)\n\n[All categories](../CATEGORIES.md)\n\n%s\n\nOne-line summaries are written by "
                    "the model, not quoted.\n\n" % (cat_name.get(c, c), len(by_cat[c]), rule.get(c, "")))
            for n in sorted(by_cat[c]):
                f.write("- **%d** %s: %s\n" % (n, link(n, "../"), gist(n)))

    # INSIGHTS.md
    rank = {"strong": 0, "moderate": 1, "weak": 2}

    def cites(ns):
        return ", ".join("[%d](%s)" % (n, anchor(n) if n in full_text else src[n]["url"]) for n in ns if n in ex)

    keep = [x for x in findings if x["authors"] >= 3]
    thin = [x for x in findings if 0 < x["authors"] < 3]
    keep.sort(key=lambda x: (rank[x["strength"]], -x["authors"], -x["questions"]))
    specific = [x for x in keep if not x.get("generic")]
    generic = [x for x in keep if x.get("generic")]
    themes = json.load(open(os.path.join(work, "findings-merged.json"))).get("meta_themes", [])
    with open(os.path.join(out, "INSIGHTS.md"), "w") as f:
        f.write("# Insights\n\nIdeas that at least three different authors arrived at independently.\n\n")
        f.write("How to read the counts:\n\n"
                "- **Authors** and **questions** count only answers that an independent check (a different model) "
                "labelled as clearly supporting the finding. Answers it judged a partial fit are listed but not counted. "
                "Each author counts once; every anonymous answer counts as its own author. Upvotes are never used.\n"
                "- **Strength:** strong = 8+ authors across 5+ different questions; moderate = 3+ authors.\n"
                "- **Generic** means a separate check matched the finding to a list of predictable Quora lessons "
                "written before the data was read. Specific findings add something to such a lesson, and novel ones "
                "match none.\n"
                "- The checks compare each finding with the model's summary and claims of each answer, not with the "
                "answer itself, and they only test answers that were cited, not ones that were missed. Every claim's "
                "quote was checked against the answer text by a script.\n"
                "- **In own field** comes from the author's Quora credential, as judged by the model.\n\n"
                "See [PLAN.md](PLAN.md) for the full method.\n\n")
        if themes:
            f.write("## Themes across categories\n\n")
            for t in themes:
                f.write("- **%s** %s\n" % (t["title"] + ".", t["statement"]))
            f.write("\n")

        def block(x):
            f.write("### %s\n\n%s\n\n" % (x["title"], x["statement"]))
            meta = [x["strength"], "%d authors" % x["authors"], "%d questions" % x["questions"]]
            if x["top_author"]:
                meta.append("%s wrote %d%% of the support" % (x["top_author"][0], round(100 * x["top_author_share"])))
            meta += ["%d in their own field" % x["in_field"], cat_name.get(x.get("category"), x.get("category", ""))]
            f.write("_%s_\n\n" % " · ".join(meta))
            if x.get("generic_check") == "specific" and x.get("adds"):
                f.write("Beyond the usual \"%s\": %s\n\n" % (x["baseline"], x["adds"]))
            elif x.get("generic") and x.get("baseline"):
                f.write("Matches the predictable lesson \"%s\".\n\n" % x["baseline"])
            f.write("Supported by: %s\n\n" % cites(x["support_checked"]))
            if x.get("partly"):
                f.write("Partly: %s\n\n" % cites(x["partly"]))
            if x.get("against"):
                f.write("Disagreeing: %s\n\n" % cites(x["against"]))

        f.write("## Findings (%d)\n\n" % len(specific))
        for x in specific:
            block(x)
        f.write("## Common but generic (%d)\n\nRepeated by several authors, but no more than the usual advice.\n\n" % len(generic))
        for x in generic:
            block(x)
        if thin:
            f.write("## Too thin to count (%d)\n\nFewer than three authors clearly support these once partial fits "
                    "are set aside.\n\n" % len(thin))
            for x in thin:
                f.write("- **%s** (%d authors): %s\n" % (x["title"], x["authors"], cites(x["support_checked"] + x.get("partly", []))))

    # INTERESTS_OVER_TIME.md: all categories, five blocks
    ns = sorted(primary)
    step = -(-len(ns) // 5)
    blocks = [ns[i:i + step] for i in range(0, len(ns), step)]
    with open(os.path.join(out, "INTERESTS_OVER_TIME.md"), "w") as f:
        f.write("# Interests over time\n\nQuora lists bookmarks newest first, so the bookmark number is a rough "
                "timeline: the first column is what was saved most recently. Exact save dates are not available; "
                "the newest answer in each block gives a lower bound. Each cell is that category's share of the "
                "block, in percent.\n\n")
        f.write("| Category | %s |\n|---|%s\n" % (" | ".join("%d-%d (to %s)" % (
            b[0], b[-1], max((src[n]["created"] or "") for n in b)[:7]) for b in blocks), "---|" * len(blocks)))
        for c in order:
            f.write("| %s | %s |\n" % (cat_name.get(c, c), " | ".join(
                "%d" % round(100 * sum(1 for n in b if primary[n] == c) / len(b)) for b in blocks)))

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
    print("CATEGORIES: %d | INSIGHTS: %d findings + %d generic + %d thin | ENTERTAINMENT: %d | time blocks: %d" % (
        len(order), len(specific), len(generic), len(thin), len(fun), len(blocks)))


if __name__ == "__main__":
    main(sys.argv[1:])
