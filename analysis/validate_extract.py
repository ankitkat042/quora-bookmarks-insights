"""Check extraction output against the batches and the source text.

Usage: python3 -I analysis/validate_extract.py BOOKMARKS.jsonl BATCH_DIR OUT_DIR [--merge MERGED.jsonl]

Checks every record: one per bookmark in its batch, required fields and allowed values,
every claim quote found verbatim in the answer text (after normalising whitespace and
quote characters), summaries not copied from the answer. With --merge, writes all valid
records to one file. Exit code 1 if any batch has errors.
"""
import collections
import json
import os
import re
import sys

KINDS = {"advice", "story", "explanation", "facts", "opinion", "humour", "fandom", "pictures", "other"}
VALUES = {"none", "low", "high"}
TYPES = {"empirical", "values", "anecdote"}


def norm(s):
    s = re.sub(r"!\[image \d+\]\([^)]*\)", " ", s or "")
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-")
    s = re.sub(r"[*_`>#]", "", s)
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def check(rec, src):
    errs = []
    for k in ("n", "summary", "kind", "insight_value", "topics", "claims"):
        if k not in rec:
            errs.append("missing " + k)
    if errs:
        return errs, 0, 0
    if rec["kind"] not in KINDS:
        errs.append("kind=%r" % rec["kind"])
    if rec["insight_value"] not in VALUES:
        errs.append("insight_value=%r" % rec["insight_value"])
    if not isinstance(rec["summary"], str) or len(rec["summary"]) < 40:
        errs.append("summary too short")
    text = norm(src["text_md"])
    # A summary sentence copied from the answer: 12+ consecutive words in common.
    words = norm(rec["summary"]).split()
    for i in range(len(words) - 11):
        if " ".join(words[i:i + 12]) in text:
            errs.append("summary copies the answer")
            break
    ok = bad = 0
    for c in rec["claims"] or []:
        if c.get("type") not in TYPES:
            errs.append("claim type=%r" % c.get("type"))
        if c.get("source") == "image":
            # Transcribed from an image: cannot be checked against the text.
            continue
        q = norm(c.get("quote", ""))
        if q and q in text:
            ok += 1
        else:
            bad += 1
    if rec["insight_value"] == "none" and rec["claims"]:
        errs.append("claims on insight_value none")
    return errs, ok, bad


def main(argv):
    src_path, batch_dir, out_dir = argv[:3]
    merge = argv[argv.index("--merge") + 1] if "--merge" in argv else None
    src = {}
    for line in open(src_path):
        r = json.loads(line)
        src[r["n"]] = r
    batches = json.load(open(os.path.join(batch_dir, "batches.json")))
    failed, merged = False, []
    totals = collections.Counter()
    for name, ns in batches.items():
        path = os.path.join(out_dir, name + ".jsonl")
        if not os.path.exists(path):
            print("%s: MISSING output" % name)
            failed = True
            continue
        recs, parse_err = {}, 0
        for line in open(path):
            if not line.strip():
                continue
            try:
                r = json.loads(line)
                recs[int(r["n"])] = r
            except (ValueError, KeyError, TypeError):
                parse_err += 1
        missing = [n for n in ns if n not in recs]
        extra = [n for n in recs if n not in set(ns)]
        errs = collections.Counter()
        qok = qbad = 0
        for n in ns:
            if n in recs:
                e, ok, bad = check(recs[n], src[n])
                qok += ok
                qbad += bad
                for x in e:
                    errs[x.split("=")[0]] += 1
                recs[n]["_quote_ok"], recs[n]["_quote_bad"] = ok, bad
                merged.append(recs[n])
        totals.update(records=len(recs), missing=len(missing), quote_ok=qok, quote_bad=qbad,
                      images=sum(int(recs[n].get("images_viewed") or 0) for n in recs))
        bad_batch = missing or extra or parse_err or errs.get("missing") or qbad or errs.get("kind") or errs.get("insight_value")
        failed |= bool(bad_batch)
        print("%s: %d/%d records%s%s%s | quotes ok %d, not found %d%s" % (
            name, len([n for n in ns if n in recs]), len(ns),
            " | MISSING %s" % missing[:10] if missing else "", " | EXTRA %s" % extra[:5] if extra else "",
            " | %d unparsable lines" % parse_err if parse_err else "", qok, qbad,
            " | issues %s" % dict(errs) if errs else ""))
    print("TOTAL", dict(totals))
    if merge:
        with open(merge, "w") as f:
            for r in sorted(merged, key=lambda r: r["n"]):
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print("merged %d records into %s" % (len(merged), merge))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
