"""Split bookmarks into batches for the per-bookmark extraction step.

Usage: python3 -I analysis/prepare_batches.py BOOKMARKS.jsonl IMAGES_DIR OMIT.txt OUT_DIR [--chars 150000]

Each batch is a markdown file holding several bookmarks with their full text. Images
that are on disk appear as [image k: /absolute/path] so the reader can open them;
others as [image k, not downloaded]. Redacted bookmarks (in OMIT.txt) are excluded.
Writes OUT_DIR/batch-NN.md and OUT_DIR/batches.json ({batch: [n, ...]}).
"""
import json
import os
import re
import sys


def main(argv):
    src, img_dir, omit_path, out = argv[:4]
    budget = int(argv[argv.index("--chars") + 1]) if "--chars" in argv else 150000
    omit = set()
    for line in open(omit_path):
        m = re.match(r"\s*(\d+)", line)
        if m:
            omit.add(int(m.group(1)))
    files = json.load(open(os.path.join(img_dir, "manifest.json")))["files"]
    on_disk = {u: os.path.abspath(os.path.join(img_dir, v["file"])) for u, v in files.items()
               if "file" in v and os.path.exists(os.path.join(img_dir, v["file"]))}

    def render(r):
        urls = iter(r["images"])

        def swap(m):
            url = next(urls, m.group(2))
            path = on_disk.get(url)
            return "[%s: %s]" % (m.group(1), path) if path else "[%s, not downloaded]" % m.group(1)

        text = re.sub(r"!\[(image \d+)\]\(([^)]*)\)", swap, r["text_md"]) or "(no text)"
        head = ["## n=%d" % r["n"],
                "question: %s" % (r["question"] or "(untitled post)"),
                "author: %s%s" % (r["author"], " (credential: %s)" % r["credential"] if r["credential"] else ""),
                "written: %s | upvotes: %s | text chars: %d | images: %d" % (r["created"], r["upvotes"], r["chars"], r["n_images"])]
        if r.get("preview_only"):
            head.append("NOTE: paywalled, only the opening of the answer is available")
        if r.get("shared"):
            s = r["shared"]
            head.append("NOTE: a post sharing another answer (%s)%s" % (
                s["status"], ", by %s" % s["author"] if s.get("author") else ""))
        return "\n".join(head) + "\n\n" + text + "\n\n---\n\n"

    os.makedirs(out, exist_ok=True)
    batches, cur, size = {}, [], 0
    rows = [json.loads(line) for line in open(src)]
    rows = [r for r in rows if r["n"] not in omit]
    if "--only" in argv:
        # Restrict to the bookmark numbers in this JSON list (used for the second pass).
        only = set(json.load(open(argv[argv.index("--only") + 1])))
        rows = [r for r in rows if r["n"] in only]
    per = int(argv[argv.index("--per") + 1]) if "--per" in argv else None

    def flush():
        nonlocal cur, size
        if cur:
            name = "batch-%02d" % (len(batches) + 1)
            with open(os.path.join(out, name + ".md"), "w") as f:
                f.write("".join(render(r) for r in cur))
            batches[name] = [r["n"] for r in cur]
        cur, size = [], 0

    for r in rows:
        if cur and (size + len(r["text_md"]) > budget or (per and len(cur) >= per)):
            flush()
        cur.append(r)
        size += len(r["text_md"])
    flush()
    json.dump(batches, open(os.path.join(out, "batches.json"), "w"))
    print("bookmarks: %d in %d batches | sizes (KB): %s" % (
        len(rows), len(batches),
        [round(os.path.getsize(os.path.join(out, b + ".md")) / 1e3) for b in batches]))
    print("image paths given: %d" % sum(open(os.path.join(out, b + ".md")).read().count(img_dir.rstrip("/").split("/")[-1] + "/") for b in batches))


if __name__ == "__main__":
    main(sys.argv[1:])
