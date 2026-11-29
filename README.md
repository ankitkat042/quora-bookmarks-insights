# quora-bookmarks-insights

When I was a teenager, I bookmarked Quora answers I liked. I thought I would revisit them when I grew up. I never got around to it. Today, I realized there are 1912 of them.

Back when Quora was actually interesting, before its downfall into cheap answers, a ton of ads and a subscription, I used to read it a lot. Whenever an answer stuck with me, I bookmarked it. They range from Naruto fan theories and JEE prep to psychology tricks, money advice, Marvel trivia, space facts and a lot of "what did you learn too late in life?", and they all fascinated me at some point.

I already tried once to collect them all manually into a folder. I could only go as high as 150.

So I finally decided to scrape them, using one of my recently bought cheap AI subscriptions. I am currently using Fable 5.2 to rank them and extract the best "insights".

## What's in here

- [EXECUTIVE_SUMMARY.md](EXECUTIVE_SUMMARY.md): the one-page version. Start here.
- [INSIGHTS.md](INSIGHTS.md): the ideas that many different authors arrived at, with who backs each one.
- [REVIEW_2026.md](REVIEW_2026.md): whether the main ones still hold in 2026, with sources, and what I and an AI council think of them.
- [CATEGORIES.md](CATEGORIES.md): every bookmark sorted into 15 categories, with a one-line summary.
- [INTERESTS_OVER_TIME.md](INTERESTS_OVER_TIME.md): how what I saved changed over the years.
- [ENTERTAINMENT.md](ENTERTAINMENT.md): the ones I saved just for fun.
- [BOOKMARKS.md](BOOKMARKS.md): all of them in one list, newest saved first, each linking to the original answer.
- [answers/](answers/): the full text with a summary on top, 100 per file.
- [data/](data/): the same thing as data, plus everything the analysis produced in [data/analysis/](data/analysis/).
- [PLAN.md](PLAN.md): the method, and what changed after it was reviewed.

The summaries are written by the model, not quoted, and they can be wrong. The original answer is always one click away.

Some numbers: 1912 bookmarks from 1367 different people, written between 2010 and 2022, mostly 2017 to 2020. The most-bookmarked writers are Sean Kernan, Andrew Ferebee, Balaji Viswanathan and Franklin Veaux.

## A few are link only, a few are redacted

The answers belong to the people who wrote them. So I only kept the link, not the text, when:

- the author marked the answer "not for reproduction" (95 of them),
- it is behind Quora's paywall (37),
- Quora flagged it as plagiarised (40).

For posts that only share someone else's answer, the original answer's flags count, and the original author gets the credit.

25 are redacted: they show up as *redacted* in the list and are left out of everything else, summaries included. Mostly Indian politics and religion, a few adult ones, and some celebrity gossip I don't want to repeat.

## How I got them out

Quora has no export button, so:

1. **`export.js`**: open `quora.com/bookmarks` while logged in, paste it into the browser console. It asks Quora for every page of bookmarks the same way the page itself does, starting from the first one, and downloads one JSON file. For posts that only share someone else's answer, it fetches that answer too. It only reads.
2. **`normalize.py`**: turns that file into a clean dataset and checks it: no gaps between pages, no duplicates, nothing missing compared with earlier partial exports.
3. **`download_images.py`**: downloads the images, since a lot of answers are mostly screenshots.
4. **`publish.py`**: builds the files in this repo and applies the link-only and redaction rules above.
5. **`analysis/`**: the summaries, categories and insights (see below).

```sh
python3 -I normalize.py RAW_EXPORT.json OUT_DIR
python3 -I download_images.py OUT_DIR/images RAW_EXPORT.json
python3 -I publish.py OUT_DIR/bookmarks.jsonl REPO_DIR --omit omit.txt --analysis WORK_DIR
python3 -I analysis/render.py WORK_DIR REPO_DIR omit.txt
node tests/export-harness.mjs export.js
```

The analysis steps in between (agents with the prompts in [analysis/prompts/](analysis/prompts/), and the scripts that prepare, validate and score their output) are described in [PLAN.md](PLAN.md).

## How the script evolved (and what I found along the way)

**The AI couldn't just open Quora for me.** Its browser tool was blocked from quora.com on my machine, so the whole thing had to become a script I paste into the console myself, plus scripts that only work on the file it downloads.

**Others had tried this.** Old bookmarklets, a Chrome extension (Quork), Selenium scrapers. Most scroll the page and scrape the HTML, which breaks every time Quora changes its layout and only gets the 3-line preview of each answer. Turns out Quora sends nothing useful in the HTML at all. Everything comes through its own GraphQL API: bookmarks arrive 10 at a time from a query called `BookmarksListQuery`, and each answer comes as structured JSON with the full text, not the preview.

**Version 1 listened while scrolling.** It scrolled the bookmarks page and recorded every response Quora sent. It worked, 270 bookmarks in the first try, but it missed the first 40, because the page had already loaded them before I pasted the script.

**Version 2 copies one request and replays it from the start.** It waits for the page to make one bookmarks request, copies its headers, and then asks for page 1, page 2, page 3 and so on itself. One copied request was enough for all 191 pages, zero errors, all 1912 in a few minutes. If Quora ever stops accepting the copied headers, it scrolls to get fresh ones, and as a last resort falls back to plain scrolling. All three cases are tested against a fake Quora page in `tests/`.

**Some bookmarks were empty shells.** About 50 were posts in Quora Spaces that only share someone else's answer, so the bookmark itself has no text. The script now opens the original answer: 36 came back, 7 had been deleted from Quora since I saved them.

**Checking it's actually complete.** The pages chain from the first bookmark to the one Quora marks as last, no duplicates, and every bookmark from my two earlier partial runs is in the final one.

**Images: most are decorative, some are the whole answer.** 9,915 images in total, about 3 GB. Reading a few by hand showed the split: a tweet screenshot that *is* the answer, next to stock photos of a crying kid or a "CLASSIFIED" folder that add nothing. So I only downloaded images for answers that are mostly pictures (about 2,800 images), and the AI opens them only where the answer depends on them.

**Quora flags a lot more than it shows.** The data carries flags you never see on the site: authors marking answers "not for reproduction", answers Quora collapsed as plagiarised or spam, images it marks as sensitive. I used those for the link-only rules, and sensitive images show up as links instead of pictures.

**The bookmark order is a timeline.** Quora doesn't say when I saved something, but it lists bookmarks newest first. In 78% of random pairs, the one I saved later is also the newer answer, so the order works as a rough timeline of what I was into.

**Summaries: 30 AI agents in parallel.** Each one read about 60 answers (and their images) and wrote a summary, a type (advice, story, fandom, humour...) and the main claims, each with a quote from the answer. A script then checks every quote against the original text (ignoring differences in spacing, quote marks and formatting): all 1,989 matched. Some quirks: there's a limit of 20 agents at a time, one agent wrote a half-finished file before overwriting it, and several skipped images they were told to open. So a second pass of 8 agents redid the 147 answers that depend on images, opening 1,332 images in total, and it was allowed to take 56 claims from text inside images (marked as such, never as quotes). One agent also refused to summarise an answer that turned out to be explicit, which is how the 25th redaction got found.

**A filter for platitudes.** Before any agent saw the data, one wrote down the 200 most predictable lessons you'd expect from Quora ("read books", "compound interest is powerful"...). The agents that wrote the findings were asked to flag the ones that only repeat those, and they flagged just 15. A separate check later flagged 27 as generic, including most of the strongest ones, so that's the label used now.

**Categories, checked twice.** One agent read all 1,887 summaries and came up with 15 categories. A second agent, given only the category rules, sorted 200 random bookmarks on its own. They agreed on 88%, and most disagreements were about where "stories" ends.

**Insights, checked three ways.** Agents grouped the 2,045 claims into ideas that at least 3 different authors made, then merged duplicates across categories: 100 findings and 6 themes. A different model then checked all 528 finding-to-answer links: 459 clearly support, 65 partly, 4 don't (dropped). Only clear support counts, each author counts once, and upvotes never count, which leaves 8 strong findings. The main Claude session also blind-checked 50 of those links (none wrong) and 25 summaries against their answers (all accurate). I haven't gone through them myself yet.

**Then I had the whole thing reviewed, and it caught real bugs.** A separate agent went through the commit like a sceptical reviewer. It found that posts sharing someone else's answer were credited to the person who shared them, not the author, which skewed some author counts. It also found that one answer marked "not for reproduction" had slipped through via a share, and that "partly" support was being counted as full support, which inflated 6 of the 14 "strong" findings. It also caught summary numbers that didn't match the data and a claim that I had hand-checked something the AI had checked. All fixed.

**Does any of it still hold?** Three research agents checked the 24 best-supported findings against current studies and guidelines, 101 sources in total. I started marking which ones I agree with, got through 8, and then handed the rest to a small council of three AI reviewers (an evidence sceptic, a practical mentor and a contrarian), who vote by majority. Result: 4 keep as they are, 17 hold with conditions, 3 should be dropped. The biggest correction is that money does buy happiness, up to well beyond the old $75,000 figure the answers leaned on. See [REVIEW_2026.md](REVIEW_2026.md).
