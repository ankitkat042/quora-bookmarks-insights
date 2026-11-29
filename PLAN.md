# Plan: from 1,912 Quora bookmarks to insights

Status (2026-11-29): all steps have run. Step 7 was cut short at the owner's request: they
answered 8 findings and a three-member AI council decided the other 16. See [What actually ran](#what-actually-ran) at the end.

## What we have

| | |
|---|---|
| Bookmarks | 1,912 (1,854 answers, 58 posts), complete and validated |
| Text | 4.08M characters, about 1.0M tokens |
| Written | 2010-2022, mostly 2017-2020 (1,630) |
| Authors | 1,367; 1,607 bookmarks carry an author credential |
| Images | 9,915 across 1,427 bookmarks; 2,803 downloaded (the image-led ones) |
| Known gaps | 37 paywalled previews (text ends in "..."), 7 shared answers deleted on Quora, 5 posts that only link out |

`bookmarks.jsonl` is the single source: one bookmark per line, numbered `n`, with link,
author, credential, date, votes, markdown text and image links in reading order.

**Bookmark order carries time.** `n` follows how recently you saved something: in 78% of
random pairs the lower `n` is the newer answer, and the newest answer date per block of
240 falls steadily from 2022-01 to 2018-03. Not exact dates, but a usable order.

**What this corpus is.** Answers that went viral on Quora in 2017-2020 and that you
saved. Median 8,100 upvotes. It is not a sample of good advice, and saving is not agreeing.

## Goal

1. Every bookmark in a category.
2. An insight analyser that merges what many bookmarks say into findings, each citing
   the bookmarks behind it, with honest support counts.
3. A one-page executive summary.
4. A current-era review: does each main finding still hold in 2026?

## Methods considered

| Method | What it does | Use here |
|---|---|---|
| TopicGPT ([arXiv 2311.01449](https://arxiv.org/abs/2311.01449)) | LLM proposes topics, merges duplicates, assigns each document with a supporting quote | Category assignment with a quote per label |
| TnT-LLM ([arXiv 2403.12173](https://arxiv.org/abs/2403.12173)) | Builds a taxonomy from summaries in minibatches: generate, update, review | Building the category list |
| LLooM ([arXiv 2404.12259](https://arxiv.org/abs/2404.12259)) | Distills texts into key points, clusters, synthesizes concepts with explicit inclusion rules, scores every text against them | Findings as testable rules, re-scored against sources |
| Clio ([Anthropic](https://www.anthropic.com/research/clio)) | Per-item facets, clustering, bottom-up hierarchy of labelled clusters | Facet design for the extraction step |
| GraphRAG global search ([arXiv 2404.16130](https://arxiv.org/abs/2404.16130)) | Summarize groups offline, then map-reduce over the summaries | Final reduce for the executive summary |
| BERTopic | Embeddings, UMAP, HDBSCAN, keyword labels | Not used: keyword topics are weaker than LLM concepts per LLooM's evaluation |

Failure modes those sources warn about: findings invented to fill a quota, citations that
do not support the claim, minority views erased in the reduce, results that depend on
processing order.

## Pipeline

### 1. Extraction, text only (all 1,912)

One record per bookmark, in batches of about 15:

- `gist`: one sentence
- `kind`: advice, story, explanation, fact list, opinion, humour, fandom, pictures, other
- `insight_value`: none / low / high (humour, fandom and picture threads may be "none")
- `claims`: 0-5 atomic lessons or claims, each with a verbatim quote
- `claim_type` per claim: empirical, values, or anecdote
- `in_field`: is the author writing within their credential's field (from `credential`)
- `time_sensitive`: facts tied to a date, price, law, technology or person
- `needs_image`: the text points at an image or is too thin to stand without one

### 2. Split the corpus

- **Entertainment catalogue**: humour, fandom and picture threads go to a short "what you
  enjoyed" list (franchises, formats, recurring jokes). No findings, no era review.
- **Insight pool**: everything with insight value low or high.

### 3. Categories

10-15 top-level categories, no subcategories, no size caps. Built TnT-LLM style from a
stratified sample, then assigned with a quote. Stability gate: rebuild on a second sample
and require 85% top-level agreement on 200 bookmarks.

### 4. Insight analyser

Across all categories at once, since self-help themes cut across topics:

1. **Platitude baseline.** Before reading the data, the model writes the 20 findings it
   would expect per category. A real finding that only restates one of these is dropped
   or marked generic. A finding that stays names something specific: a mechanism, a
   condition, or who it does not apply to.
2. **Group claims** into findings, each with an inclusion rule (LLooM style).
3. **Honest support counts.** Distinct authors and distinct questions, the top author's
   share, each author's weight capped (one author cannot carry a finding), every
   Anonymous answer counted separately, expert (`in_field`) versus lay support shown.
   Votes are never used as weight.
4. **Keep the top 15-25 findings**, plus a long-tail list of single-source ideas worth a look.

### 5. Images, targeted

Only for bookmarks where `needs_image` is true and that are in the insight pool or cited
by a finding, not all 9,915.

- Pilot on bookmarks, not images, stratified by image count. A small model labels each
  image essential / supporting / decorative and transcribes the essential ones.
- Measured against my hand labels: recall on essential images (the costly error is an
  essential image marked decorative), and transcription errors, reported separately.
- Image-derived text is marked as model-written, never quoted as verbatim.
- People in photos are described, never identified by face.

Hand test so far: 5 images, all read correctly; 1 essential, 2 supporting, 2 decorative.

### 6. Support check

A separate prompt, not the one that wrote the findings, labels every finding-citation pair
**supports / partly / does not support**. Then the main Claude session ("I" in this plan) hand-checks 50 random pairs and publishes
the error rate. Gate: under 10% wrong, or the analyser is fixed and re-run.

### 7. Your pass (about 15 minutes)

You mark 30 findings: agree / disagree / never thought about it. The "what you believe"
part of the summary is written only from these.

### 8. Current-era review

For the 15-25 kept findings only:

- Empirical claims need a dated source; otherwise the verdict is **unverified**, never
  "wrong".
- Anecdotes get a check of where they come from (several popular stories in the sample
  are known to be embellished or made up).
- Values claims are labelled as judgement, mine, and kept apart from checked facts.
- Each verdict gives the strongest opposing view and what would change it.
- Watch list of findings that did not replicate: ego depletion, power posing,
  growth-mindset effect sizes, the 10,000-hour rule, 80/20 as a law of nature.
- `time_sensitive` facts (prices, statistics, laws) go straight here.
- Note what changed since 2017-2020: AI tools, remote work, inflation, platform shifts.

### 9. Outputs

- `EXECUTIVE_SUMMARY.md`: one page, framed as "what went viral and you saved".
- `INSIGHTS.md`: findings with support counts, citations, verdicts.
- `CATEGORIES.md`: every bookmark under its category.
- `INTERESTS_OVER_TIME.md`: categories by bookmark order.
- `ENTERTAINMENT.md`: the catalogue from step 2.

### 10. Validation, end to end

- Every citation points to an existing bookmark; every quote appears verbatim in it.
- The support check and hand audit from step 6.
- Coverage: share of the insight pool feeding at least one finding; list the rest.
- Spot-check 25 random bookmarks by hand against their category and claims.

## How it runs

Scripts in this repo do the deterministic parts (batching, merging, counting, validation).
The LLM steps run either as:

- **A. Claude Code subagents**: no API key; harder to rerun exactly.
- **B. A script calling the Claude API** (Batches API for steps 1 and 3): reproducible and
  cheaper per token; needs an API key on your account.

Rough volume: step 1 about 1.3M input tokens. Images were the largest item, about 6M
tokens for 3,858 images; targeting them in step 5 cuts that to the bookmarks that need it.

## What the review changed

An independent reviewer critiqued the first draft against a sample of the data. Accepted:

| Problem | Change |
|---|---|
| Validation only checked that quotes exist, not that they support the finding | Separate support check plus a 50-pair hand audit with a gate (step 6) |
| Nothing stopped generic self-help platitudes | Platitude baseline before reading the data (step 4) |
| Memes and fandom forced through insight extraction | Split into an entertainment catalogue (step 2) |
| Images took about 80% of the tokens before anyone knew they mattered | Images moved after extraction and targeted (step 5) |
| Image pilot sampled images, so long picture threads dominated it | Pilot samples bookmarks and measures recall on essential images |
| Repeated questions and prolific authors inflated support | Distinct authors and questions, author caps (step 4) |
| Corpus reflects virality | Votes never used as weight; summary framed accordingly |
| Saving was treated as agreeing | Your agree/disagree pass (step 7) |
| Era review mixed opinion and fact | Claim types, dated sources, "unverified" default, counterview (step 8) |
| Bookmark order thrown away | Interests over time from `n` (verified above) |
| Credentials unused | `in_field` tag and expert vs lay support |
| Category caps would force splits; no stability metric | Caps dropped, one level, 85% stability gate |

## Not done

- No exact bookmark dates; only order.
- No raw data or images in the repo. Full answer text is published, except the link-only and
  redacted ones; the repo owner decided on 2026-11-29 that this holds whether the repo is private
  or public.

## What actually ran

All LLM steps ran as Claude Code subagents (option A). Prompts are in `analysis/prompts/`;
everything between them is a script.

| Step | How | Result |
|---|---|---|
| Redaction | `omit.txt` (kept local), applied before any analysis | 25 bookmarks excluded from every input and output; 24 chosen by review of all titles, 1 found by an extraction agent |
| Images | `download_images.py --urls` for image-led bookmarks, first 8 images each | 2,803 images on disk (702 MB, not in the repo) |
| 1. Extraction | `prepare_batches.py` → 30 agents (`extract.md`) → `validate_extract.py` | 1,887 records; 1,989 text quotes, all found verbatim |
| 1b. Image pass | 8 agents (`fixup.md`) on 147 image-dependent bookmarks | 1,332 images opened in total; 56 claims transcribed from images, marked `source: image` |
| 2. Split | `kind` + `insight_value` | 518 entertainment-only bookmarks, no findings drawn from them |
| 3. Categories | 1 agent (`categories.md`) + 1 independent agent on 200 (`assign_check.md`) | 15 categories, 88% agreement (gate 85%) |
| 4. Findings | platitude baseline (`platitudes.md`, written before any data) → 4 agents by category group (`findings.md`) → 1 merge agent (`merge.md`) | 113 → 100 findings, 15 generic, 6 cross-category themes |
| 6. Support check | `stages.py pairs` → 3 agents on a different model (`support.md`) | 528 pairs: 459 supports, 65 partly, 4 no (dropped) |
| 6b. Hand audit | 50 random pairs labelled blind by the main Claude session (not by the repo owner) | 0 wrong; 46/50 agree with the support check; disagreements only supports vs partly |
| Scoring | `stages.py score` | counting only `supports` (not `partly`): distinct authors and questions, top-author share, in-field count; 8 strong, 85 moderate, 7 weak |
| Generic check | 1 independent agent (`generic.md`) compares each finding with the baseline | 27 generic, 23 specific, 50 novel; replaces the finding writers' own flag (15) |
| 10. Spot-check | 25 random summaries read against their answers by the main session | 25 accurate in substance; 1 had added a verdict, removed |
| 10. Coverage | `stages.py score` output | 354 of 1,186 answers with insight value (30%) clearly support a finding |
| 9. Outputs | `publish.py --analysis`, `render.py`; executive summary written by hand from the scored findings | see README |

Differences from the plan above:

- **Findings were built per category group, then merged**, not over all claims at once: four
  agents each saw about 500 claims, and a merge step joined 11 cross-category duplicates.
- **Categories are one level** (15) with no subcategories, as the review recommended. The
  stability check reused the same rules on a new sample rather than rebuilding the categories.
- **The support check passed almost everything** (4 of 528 rejected). That is expected, because
  the finding agents only listed claims that fit each rule. It checks each citation against the
  model's summary and claims, not the answer itself, and it cannot find citations that were
  missed, so it catches mis-citations rather than weak findings.
- **Only clear support counts.** The first scoring counted `partly` as support; a review of the
  commit caught it, and 6 of 14 "strong" findings dropped to moderate.
- **The generic flag comes from a separate check**, because the finding writers flagged only 15
  and missed several near-verbatim matches with the baseline.
- **Shared posts are credited to the original author**, and the original answer's Quora flags
  apply. The first version credited the person who shared the post and missed one "not for
  reproduction" answer this way.
- **Claim types are counted per answer**, not per finding, because the merge input's counts did
  not add up.

### Steps 7 and 8 (2026-11-29)

| Step | How | Result |
|---|---|---|
| 7. Agree pass | 24 findings (all 8 strong ones plus the best-supported others); the owner answered 8 before seeing any research, then asked not to be asked more | owner: 6 agree, 1 partly, 1 never thought about it (the third round was stopped at their request) |
| 7b. Council | 3 agents in fixed roles (`council.md`): evidence sceptic, practical mentor, contrarian; majority decides, ties go to "partly" | 4 agree, 17 partly, 3 disagree |
| 8. 2026 review | 3 research agents (`era.md`) with web search, at most 4 searches per finding | 101 sources; 1 holds, 20 hold with caveats, 1 weak evidence, 1 unverified, 1 judgement; `render_era.py` → REVIEW_2026.md |

Of the 101 source links, 46 open for an automated check; most of the rest are publishers that block
scripts (HTTP 403), and one moved PDF was repointed to the official site.
