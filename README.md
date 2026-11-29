# quora-bookmarks-insights

Export every Quora bookmark into one clean dataset, then turn it into categories,
cited findings and a short executive summary.

## Pipeline so far

| Step | File | Runs where |
|---|---|---|
| 1. Export bookmarks | `export.js` | Browser console on `https://www.quora.com/bookmarks`, logged in |
| 2. Build the dataset and validate it | `normalize.py` | Locally |
| 3. Download images | `download_images.py` | Locally |
| 4. Categories and insights | see [PLAN.md](PLAN.md) | Not built yet |

### 1. Export

Open `https://www.quora.com/bookmarks`, open DevTools, paste `export.js` into the Console
and press Enter. It:

- scrolls until the page makes one bookmarks request of its own and copies its headers;
- requests every page from the first bookmark with those headers (falls back to
  scrolling if that stops working);
- for posts that only share someone else's answer, loads that answer's text;
- downloads `quora-bookmarks-raw-YYYY-MM-DD.json` and shows a badge saying whether the
  export is complete.

It only reads. Set `window.__qbStop = true` to stop early and still get the file.

### 2. Dataset

```sh
python3 -I normalize.py RAW_EXPORT.json OUT_DIR [EARLIER_PARTIAL_EXPORT.json ...]
```

Writes `bookmarks.jsonl` (one bookmark per line) and `bookmarks.md` (readable archive), and
prints a validation report: page chain complete, duplicates, missing fields, paywalled
previews, unresolved shared answers, image counts.

### 3. Images

```sh
python3 -I download_images.py OUT_DIR RAW_EXPORT.json [--limit N]
```

Fetches only https images on Quora's image server, skips files already on disk, and
writes `manifest.json` mapping each bookmark to its images in reading order.

## Tests

```sh
node tests/export-harness.mjs export.js
```

Runs `export.js` against a fake Quora page in three cases: normal, headers that expire
mid-run, and direct requests blocked (falls back to scrolling).

## Data

Exports, images and the built dataset are git-ignored: they are personal, and the
answers belong to their authors.
