"""Turn a raw Quora bookmarks export into one clean dataset.

Usage: python3 -I normalize.py RAW_EXPORT.json OUT_DIR [EARLIER_EXPORT.json ...]

Writes OUT_DIR/bookmarks.jsonl (one bookmark per line), OUT_DIR/bookmarks.md
(readable archive) and prints a validation report. Earlier partial exports, if
given, are only used to cross-check that nothing from them is missing.
"""
import collections
import datetime
import json
import os
import statistics
import sys
import urllib.parse

SITE = "https://www.quora.com"


def loads(s):
    try:
        v = json.loads(s) if isinstance(s, str) else s
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


def wrap(text, mark):
    core = text.strip()
    if not core:
        return text
    lead = text[: len(text) - len(text.lstrip())]
    tail = text[len(text.rstrip()):]
    return lead + mark + core + mark + tail


def span_md(span, images):
    t = span.get("text") or ""
    m = span.get("modifiers") or {}
    if "image" in m:
        url = m.get("master_url") or m.get("image")
        images.append(url)
        return "![image %d](%s)" % (len(images), url)
    if isinstance(m.get("embed"), dict):
        e = m["embed"]
        return "[%s](%s)" % ((e.get("title") or e.get("url") or "link").replace("\n", " "), e.get("url") or "")
    if isinstance(m.get("citation"), dict):
        return "[%s]" % m["citation"].get("index", "*")
    if m.get("math"):
        t = "$" + t + "$"
    elif m.get("code"):
        t = "`" + t + "`"
    if m.get("bold"):
        t = wrap(t, "**")
    if m.get("italic"):
        t = wrap(t, "_")
    link = m.get("link")
    if isinstance(link, dict) and link.get("url") and t.strip():
        t = "[%s](%s)" % (t.strip(), link["url"])
    return t


def render(content):
    """Quora rich-text JSON -> (markdown, text characters, image urls)."""
    doc = loads(content)
    images, blocks, chars, number = [], [], 0, 0
    for sec in doc.get("sections", []):
        kind = sec.get("type")
        spans = sec.get("spans") or []
        chars += sum(len(s.get("text") or "") for s in spans if "image" not in (s.get("modifiers") or {}))
        body = "".join(span_md(s, images) for s in spans).strip("\n")
        pad = "  " * int(sec.get("indent") or 0)
        number = number + 1 if kind == "ordered-list" else 0
        if kind == "horizontal-rule":
            line = "---"
        elif not body.strip():
            continue
        elif kind == "ordered-list":
            line = "%s%d. %s" % (pad, number, body)
        elif kind == "unordered-list":
            line = "%s- %s" % (pad, body)
        elif kind == "code":
            line = "```\n%s\n```" % body
        else:
            line = body
        if sec.get("quoted"):
            line = "\n".join("> " + part for part in line.split("\n"))
        is_item = kind in ("ordered-list", "unordered-list")
        if is_item and blocks and blocks[-1][0]:
            blocks[-1] = (True, blocks[-1][1] + "\n" + line)
        else:
            blocks.append((is_item, line))
    return "\n\n".join(b for _, b in blocks), chars, images


def plain(content):
    doc = loads(content)
    return " ".join("".join(s.get("text") or "" for s in sec.get("spans") or []) for sec in doc.get("sections", [])).strip()


def author_of(obj):
    a = (obj or {}).get("author") or {}
    if not a or a.get("isAnon"):
        return "Anonymous", None
    n = (a.get("names") or [{}])[0]
    parts = [n.get("givenName") or "", n.get("familyName") or ""]
    if n.get("reverseOrder"):
        parts.reverse()
    url = a.get("profileUrl")
    return " ".join(p for p in parts if p).strip() or "Unknown", (SITE + url if url and url.startswith("/") else url)


def when(us):
    try:
        return datetime.datetime.fromtimestamp(int(us) / 1e6, datetime.timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def key(url):
    """One spelling per answer link: no query, percent-escapes decoded, lower case."""
    return urllib.parse.unquote(url.split("?")[0]).lower()


def absolute(url):
    return SITE + url if isinstance(url, str) and url.startswith("/") else url


def edges(raw):
    for page in raw.get("pages", []):
        conn = ((page.get("json", {}).get("data") or {}).get("viewer") or {}).get("entityBookmarksConnection")
        for e in (conn or {}).get("edges", []):
            yield (e.get("node") or {}).get("contentObject") or {}


def ordered(raw):
    """Bookmarks in Quora's order, following the page chain from the start."""
    by = {}
    for page in raw.get("pages", []):
        conn = ((page.get("json", {}).get("data") or {}).get("viewer") or {}).get("entityBookmarksConnection")
        if conn:
            by.setdefault(str((page.get("variables") or {}).get("after")), conn)
    out, cur, complete = [], "None", False
    while cur in by:
        conn = by.pop(cur)
        out += [(e.get("node") or {}).get("contentObject") or {} for e in conn["edges"]]
        if not conn["pageInfo"].get("hasNextPage") or not conn["edges"]:
            complete = True
            break
        cur = str(conn["pageInfo"].get("endCursor"))
    return out, complete, len(by)


def shared_of(co, embeds):
    """A post that only shares something: return what it shares."""
    for sec in loads(co.get("content")).get("sections", []):
        for s in sec.get("spans") or []:
            e = (s.get("modifiers") or {}).get("embed")
            if not isinstance(e, dict) or not e.get("url"):
                continue
            url = e["url"].replace("http://www.quora.com", SITE)
            info = {"url": url, "title": e.get("title") or None, "status": "external link"}
            if e.get("type") == "quora" and "/answer/" in url:
                got = embeds.get(key(url)) or {}
                info["status"] = "resolved" if got.get("answer") else "unavailable on Quora"
                info["answer"] = got.get("answer")
            elif e.get("type") == "quora":
                info["status"] = "quora link (not an answer)"
            return info
    return None


def build(raw):
    cos, complete, leftover = ordered(raw)
    embeds = {key(u): v for u, v in (raw.get("embeds") or {}).items()}
    rows = []
    for n, co in enumerate(cos, 1):
        kind = (co.get("__typename") or "").lower()
        md, chars, images = render(co.get("content"))
        name, profile = author_of(co)
        q = co.get("question") or {}
        row = {
            "n": n,
            "type": kind,
            "id": co.get("id"),
            "url": absolute(co.get("url") or co.get("permaUrl")),
            "question": plain(q.get("title")) or plain(co.get("title")) or None,
            "question_url": absolute(q.get("url")),
            "author": name,
            "author_url": profile,
            "credential": (co.get("authorCredential") or {}).get("translatedString"),
            "space": (co.get("tribe") or {}).get("nameString"),
            "created": when(co.get("creationTime")),
            "upvotes": co.get("numUpvotes"),
            "views": co.get("numViews"),
            "comments": co.get("numDisplayComments"),
            "shares": co.get("numShares"),
            "full_access": co.get("viewerHasAccess"),
            "preview_only": co.get("viewerHasAccess") is False,
            "shared": None,
        }
        if kind == "post" and chars < 400:
            sh = shared_of(co, embeds)
            if sh:
                ans = sh.pop("answer", None)
                row["shared"] = sh
                if ans:
                    amd, achars, aimgs = render(ans.get("content"))
                    aname, aprofile = author_of(ans)
                    sh.update(author=aname, author_url=aprofile, created=when(ans.get("creationTime")),
                              upvotes=ans.get("numUpvotes"), views=ans.get("numViews"))
                    own = "" if chars == 0 else md.split("[")[0].strip()
                    md = (own + "\n\n" if own else "") + amd
                    chars, images = achars + (chars if own else 0), aimgs
                    row["question"] = row["question"] or plain((ans.get("question") or {}).get("title")) or sh["title"]
                    # The bookmark is someone's share; the content and its credit belong to
                    # the original answer's author.
                    row.update(shared_by=row["author"], post_url=row["url"],
                               author=aname, author_url=aprofile,
                               credential=(ans.get("authorCredential") or {}).get("translatedString"),
                               created=when(ans.get("creationTime")) or row["created"],
                               upvotes=ans.get("numUpvotes"), views=ans.get("numViews"),
                               url=absolute(ans.get("url") or ans.get("permaUrl")) or sh["url"])
                    row["flags"] = flags_of(co) | flags_of(ans)
                else:
                    row["question"] = row["question"] or sh["title"]
        row.setdefault("flags", flags_of(co))
        row["flags"] = sorted(row["flags"])
        row.update(chars=chars, n_images=len(images), images=images, text_md=md)
        rows.append(row)
    return rows, complete, leftover


def flags_of(obj):
    """Quora's own flags on an answer or post that decide what may be republished."""
    out = set()
    if obj.get("isNotForReproduction") or obj.get("notForReproduction"):
        out.add("not_for_reproduction")
    if str(obj.get("moderationCollapseType") or "").startswith("plagiarism"):
        out.add("plagiarism")
    if obj.get("viewerHasAccess") is False:
        out.add("paywalled")
    sensitive = any((s.get("modifiers") or {}).get("is_sensitive")
                    for sec in loads(obj.get("content")).get("sections", []) for s in sec.get("spans") or [])
    if sensitive or obj.get("shouldBlurAllImages"):
        out.add("sensitive_images")
    return out


def write_md(rows, path):
    with open(path, "w") as f:
        f.write("# Quora bookmarks (%d)\n\n" % len(rows))
        for r in rows:
            f.write("## %d. %s\n\n" % (r["n"], (r["question"] or "(untitled post)").replace("\n", " ")))
            who = r["author"] + (", " + r["credential"] if r["credential"] else "")
            if r["shared"] and r["shared"].get("author"):
                who = "%s (shared in %s by %s)" % (r["shared"]["author"], r["space"] or "a Space", r["author"])
            bits = [who, r["created"] or "no date", "%s upvotes" % r["upvotes"], "%s views" % r["views"]]
            f.write("_%s_  \n%s\n\n" % (" · ".join(str(b) for b in bits), r["url"]))
            if r["shared"] and r["shared"]["status"] != "resolved":
                f.write("_Shares %s: %s_\n\n" % (r["shared"]["status"], r["shared"]["url"]))
            f.write((r["text_md"] or "_(no text)_") + "\n\n")


def pct(values, p):
    s = sorted(values)
    return s[min(len(s) - 1, int(len(s) * p))]


def report(rows, complete, leftover, raw, earlier):
    n = len(rows)
    print("== completeness ==")
    print("bookmarks: %d | chain reaches Quora's last page: %s | pages outside chain: %d | export errors: %d" % (
        n, complete, leftover, len(raw.get("errors") or [])))
    ids = [r["id"] for r in rows]
    print("unique ids: %d | duplicates: %d | types: %s" % (len(set(ids)), n - len(set(ids)), dict(collections.Counter(r["type"] for r in rows))))
    for path in earlier:
        with open(path) as f:
            old = [c.get("id") for c in edges(json.load(f))]
        missing = [i for i in set(old) if i not in set(ids)]
        print("earlier export %s: %d bookmarks, missing from full export: %d" % (os.path.basename(path), len(set(old)), len(missing)))
    print("== fields ==")
    for k in ("url", "author", "question", "created", "upvotes", "views"):
        print("  missing %-9s %d" % (k + ":", sum(1 for r in rows if r[k] in (None, "", "Unknown"))))
    print("  anonymous authors: %d | no full access (paywalled): %d" % (
        sum(r["author"] == "Anonymous" for r in rows), sum(r["full_access"] is False for r in rows)))
    print("== content ==")
    chars = [r["chars"] for r in rows]
    print("text chars: total %.2fM | median %d | p90 %d | max %d | five longest %s" % (
        sum(chars) / 1e6, statistics.median(chars), pct(chars, 0.9), max(chars), sorted(chars)[-5:]))
    print("no text and no images: %d | no text but images: %d | under 200 chars with images: %d" % (
        sum(1 for r in rows if not r["chars"] and not r["n_images"]),
        sum(1 for r in rows if not r["chars"] and r["n_images"]),
        sum(1 for r in rows if r["chars"] < 200 and r["n_images"])))
    locked = [r["chars"] for r in rows if r["full_access"] is False]
    if locked:
        cut = sum(1 for r in rows if r["preview_only"] and r["text_md"].rstrip().endswith("..."))
        print("paywalled items: %d, of which text ends in '...': %d | text chars median %d" % (len(locked), cut, statistics.median(locked)))
    imgs = sum(r["n_images"] for r in rows)
    print("images: %d across %d bookmarks | image-led (<800 chars): %d bookmarks, %d images" % (
        imgs, sum(1 for r in rows if r["n_images"]),
        sum(1 for r in rows if r["n_images"] and r["chars"] < 800),
        sum(r["n_images"] for r in rows if r["chars"] < 800)))
    print("== shared posts ==")
    print(" ", dict(collections.Counter(r["shared"]["status"] for r in rows if r["shared"])),
          "| posts with their own text:", sum(1 for r in rows if r["type"] == "post" and not r["shared"]))
    print("== profile ==")
    years = collections.Counter((r["created"] or "none")[:4] for r in rows)
    print("written in:", " ".join("%s:%d" % kv for kv in sorted(years.items())))
    print("top authors:", ", ".join("%s (%d)" % kv for kv in collections.Counter(
        (r["shared"] or {}).get("author") or r["author"] for r in rows).most_common(12)))
    print("distinct authors: %d | spaces: %s" % (
        len({r["author"] for r in rows}),
        ", ".join("%s (%d)" % kv for kv in collections.Counter(r["space"] for r in rows if r["space"]).most_common(6))))
    ups = [r["upvotes"] or 0 for r in rows]
    print("upvotes: median %d | p90 %d | max %d" % (statistics.median(ups), pct(ups, 0.9), max(ups)))


def main(argv):
    raw_path, out_dir, earlier = argv[0], argv[1], argv[2:]
    with open(raw_path) as f:
        raw = json.load(f)
    rows, complete, leftover = build(raw)
    os.makedirs(out_dir, exist_ok=True)
    jl = os.path.join(out_dir, "bookmarks.jsonl")
    with open(jl, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    write_md(rows, os.path.join(out_dir, "bookmarks.md"))
    with open(jl) as f:
        back = [json.loads(line) for line in f]
    report(rows, complete, leftover, raw, earlier)
    print("== files ==")
    print("bookmarks.jsonl: %d lines read back, %.1f MB | bookmarks.md: %.1f MB" % (
        len(back), os.path.getsize(jl) / 1e6, os.path.getsize(os.path.join(out_dir, "bookmarks.md")) / 1e6))


if __name__ == "__main__":
    main(sys.argv[1:])
