"""Render the 2026 review: does each main finding still hold, who agrees, and why.

Usage: python3 -I analysis/render_era.py WORK_DIR ERA_DIR OUT_DIR

Reads ERA_DIR/pick.json, era-*.json (research), owner.json (the repo owner's own answers),
council-*.json (three council members) and WORK_DIR/findings-scored.json. Writes
OUT_DIR/REVIEW_2026.md (the views section at the top comes from ERA_DIR/views.md) and
OUT_DIR/data/analysis/review-2026.json.
"""
import collections
import glob
import json
import os
import sys

ORDER = {"agree": 0, "partly": 1, "disagree": 2}


def main(argv):
    work, era_dir, out = argv[:3]
    findings = {x["id"]: x for x in json.load(open(os.path.join(work, "findings-scored.json")))}
    pick = json.load(open(os.path.join(era_dir, "pick.json")))
    era = {}
    for p in sorted(glob.glob(os.path.join(era_dir, "era-*.json"))):
        era.update(json.load(open(p)))
    owner = json.load(open(os.path.join(era_dir, "owner.json")))["answers"]
    council = {os.path.basename(p)[8:-5]: json.load(open(p)) for p in sorted(glob.glob(os.path.join(era_dir, "council-*.json")))
               if not p.endswith("council-input.md")}
    rows = []
    for fid in pick:
        votes = {m: (c.get(fid) or {}).get("stance") for m, c in council.items()}
        tally = collections.Counter(v for v in votes.values() if v)
        top = max(tally.items(), key=lambda kv: (kv[1], -ORDER.get(kv[0], 9)))[0] if tally else None
        majority = top if tally[top] >= 2 else "partly"
        rows.append(dict(id=fid, title=findings[fid]["title"], statement=findings[fid]["statement"],
                         owner=owner.get(fid), council=majority, votes=votes,
                         reasons={m: (c.get(fid) or {}).get("reason") for m, c in council.items()},
                         **{k: era[fid].get(k) for k in ("type", "testable", "verdict", "sources", "changed",
                                                         "opposing", "would_change", "view")}))
    os.makedirs(os.path.join(out, "data", "analysis"), exist_ok=True)
    json.dump(rows, open(os.path.join(out, "data", "analysis", "review-2026.json"), "w"), indent=1)

    views = open(os.path.join(era_dir, "views.md")).read().strip()
    with open(os.path.join(out, "REVIEW_2026.md"), "w") as f:
        f.write("# Does it still hold in 2026?\n\n")
        f.write("The %d most-supported findings from [INSIGHTS.md](INSIGHTS.md), checked against current evidence. "
                "For each: what the research says now, what changed since the answers were written (mostly "
                "2017-2020), and whether to believe it.\n\n" % len(rows))
        f.write("- **Me**: my own answer, given before I saw any of the research (8 findings).\n"
                "- **Council**: the majority of three AI reviewers (an evidence sceptic, a practical mentor for "
                "people in their twenties in India, and a contrarian), who read the research summary. I asked "
                "them to decide the rest instead of me.\n"
                "- **2026 evidence**: the verdict of a research pass that searched for current studies, "
                "guidelines and data, with sources below. Opinions are labelled as views.\n\n")
        f.write(views + "\n\n")
        f.write("## At a glance\n\n| Finding | Me | Council | 2026 evidence |\n|---|---|---|---|\n")
        for r in rows:
            f.write("| [%s](#%s) | %s | %s (%s) | %s |\n" % (
                r["title"], r["id"].lower(), r["owner"] or "", r["council"],
                " / ".join((r["votes"][m] or "-")[0].upper() for m in sorted(r["votes"])), r["verdict"]))
        f.write("\nCouncil votes in brackets: contrarian / mentor / sceptic (A agree, P partly, D disagree).\n\n")
        for r in rows:
            f.write('<a id="%s"></a>\n\n## %s\n\n%s\n\n' % (r["id"].lower(), r["title"], r["statement"]))
            f.write("**2026 evidence: %s.** %s\n\n" % (r["verdict"], r.get("testable") or ""))
            if r.get("changed"):
                f.write("**What changed:** %s\n\n" % r["changed"])
            if r.get("opposing"):
                f.write("**Strongest opposing view:** %s\n\n" % r["opposing"])
            if r.get("view"):
                f.write("**View for 2026:** %s\n\n" % r["view"])
            f.write("**Me:** %s · **Council:** %s\n\n" % (r["owner"] or "not asked", r["council"]))
            for m in sorted(r["reasons"]):
                if r["reasons"][m]:
                    f.write("- %s (%s): %s\n" % (m.capitalize(), r["votes"][m], r["reasons"][m]))
            if r.get("sources"):
                f.write("\nSources:\n\n")
                for s in r["sources"]:
                    # Parentheses would end a markdown link early (e.g. Lancet and Cell URLs).
                    url = (s.get("url") or "").replace("(", "%28").replace(")", "%29")
                    f.write("- [%s](%s), %s%s. %s\n" % (s.get("title"), url, s.get("publisher") or "",
                                                       ", %s" % s["year"] if s.get("year") else "", s.get("shows") or ""))
            f.write("\n")
    print("review: %d findings | council: %s | verdicts: %s" % (
        len(rows), dict(collections.Counter(r["council"] for r in rows)), dict(collections.Counter(r["verdict"] for r in rows))))


if __name__ == "__main__":
    main(sys.argv[1:])
