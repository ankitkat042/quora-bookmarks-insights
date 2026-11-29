"""Download the images referenced by Quora bookmark exports.

Usage: python3 -I download_images.py OUT_DIR RAW_EXPORT.json [RAW_EXPORT.json ...] [--limit N]

Writes OUT_DIR/<image-id>.<ext> and OUT_DIR/manifest.json, which lists, for each
bookmark, its images in the order they appear in the answer. Safe to rerun: files
already present are skipped. Only https links on Quora's image server are fetched.
"""
import concurrent.futures
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

MAX_BYTES = 30 * 1024 * 1024
EXT = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif", "image/webp": "webp"}
UA = "Mozilla/5.0 (compatible; bookmark-archiver)"


def allowed(url):
    u = urllib.parse.urlparse(url)
    return u.scheme == "https" and (u.hostname or "").endswith(".quoracdn.net")


def image_id(url):
    name = urllib.parse.urlparse(url).path.rsplit("/", 1)[-1]
    return re.sub(r"[^A-Za-z0-9_-]", "_", name)[:120]


def images_in(content):
    try:
        doc = json.loads(content or "{}")
    except ValueError:
        return []
    found = []
    for sec in doc.get("sections", []):
        for span in sec.get("spans", []):
            m = span.get("modifiers") or {}
            if "image" not in m:
                continue
            url = m.get("master_url") or m.get("image")
            if isinstance(url, str) and allowed(url):
                found.append({"url": url, "width": m.get("width"), "height": m.get("height")})
    return found


def bookmarks(paths):
    """Yield (bookmark id, content) for every bookmark and fetched shared answer."""
    seen = set()
    for path in paths:
        with open(path) as f:
            d = json.load(f)
        for page in d.get("pages", []):
            conn = ((page.get("json", {}).get("data") or {}).get("viewer") or {}).get("entityBookmarksConnection")
            for edge in (conn or {}).get("edges", []):
                co = (edge.get("node") or {}).get("contentObject") or {}
                if co.get("id") and co["id"] not in seen:
                    seen.add(co["id"])
                    yield co["id"], co.get("content")
        for url, e in (d.get("embeds") or {}).items():
            key = "shared:" + url
            if e.get("answer") and key not in seen:
                seen.add(key)
                yield key, e["answer"].get("content")


def fetch(url, out_dir):
    iid = image_id(url)
    last = "unknown error"
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "image/*"})
            with urllib.request.urlopen(req, timeout=40) as r:
                ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype not in EXT:
                    return {"url": url, "error": "not an image: " + ctype}
                data = r.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                return {"url": url, "error": "too large"}
            name = iid + "." + EXT[ctype]
            tmp = os.path.join(out_dir, name + ".part")
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, os.path.join(out_dir, name))
            return {"url": url, "file": name, "bytes": len(data)}
        except urllib.error.HTTPError as e:
            last = "HTTP %s" % e.code
            if e.code in (403, 404, 410):
                break
        except Exception as e:  # network errors: retry
            last = type(e).__name__
        time.sleep(2 * (attempt + 1))
    return {"url": url, "error": last}


def main(argv):
    limit = None
    only = None
    if "--urls" in argv:
        # Restrict to the image links listed in this file, one per line.
        i = argv.index("--urls")
        with open(argv[i + 1]) as f:
            only = {line.strip() for line in f if line.strip()}
        argv = argv[:i] + argv[i + 2:]
    if "--limit" in argv:
        i = argv.index("--limit")
        limit = int(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    out_dir, paths = argv[0], argv[1:]
    os.makedirs(out_dir, exist_ok=True)
    manifest_path = os.path.join(out_dir, "manifest.json")
    files = {}  # url -> {file, bytes} or {error}
    if os.path.exists(manifest_path):
        with open(manifest_path) as f:
            files = json.load(f).get("files", {})

    by_bookmark = {}
    for bid, content in bookmarks(paths):
        imgs = images_in(content)
        if imgs:
            by_bookmark[bid] = imgs
    urls = []
    for imgs in by_bookmark.values():
        for im in imgs:
            done = files.get(im["url"], {})
            have = done.get("file") and os.path.exists(os.path.join(out_dir, done["file"]))
            if not have and im["url"] not in urls and (only is None or im["url"] in only):
                urls.append(im["url"])
    total = sum(len(v) for v in by_bookmark.values())
    todo = urls[:limit] if limit else urls
    print("bookmarks with images: %d | image links: %d | to download now: %d" % (len(by_bookmark), total, len(todo)))

    ok = failed = size = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for n, res in enumerate(pool.map(lambda u: fetch(u, out_dir), todo), 1):
            files[res["url"]] = {k: v for k, v in res.items() if k != "url"}
            if "file" in res:
                ok += 1
                size += res["bytes"]
            else:
                failed += 1
            if n % 100 == 0:
                print("  %d/%d" % (n, len(todo)), flush=True)

    with open(manifest_path, "w") as f:
        json.dump({"files": files, "bookmarks": by_bookmark}, f)
    errors = {}
    for v in files.values():
        if "error" in v:
            errors[v["error"]] = errors.get(v["error"], 0) + 1
    on_disk = sum(v.get("bytes", 0) for v in files.values())
    print("downloaded now: %d (%.1f MB) | failed now: %d | on disk in total: %d files, %.1f MB" % (
        ok, size / 1e6, failed, sum(1 for v in files.values() if "file" in v), on_disk / 1e6))
    if errors:
        print("failures by reason:", errors)


if __name__ == "__main__":
    main(sys.argv[1:])
