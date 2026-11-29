# Extraction, second pass: answers that depend on images

These bookmarks were summarised in a first pass that opened too few of their images, or
whose content is only in images. Redo their records from scratch.

Follow `analysis/prompts/extract.md` exactly, with two changes:

1. **Open the images.** For every `[image k: /absolute/path]` in a bookmark, open up to 4,
   or up to 8 when each image carries its own text or point (tweets, quote cards,
   screenshots of advice, comics). Base the summary on what they actually show.
2. **Claims may come from images.** When a lesson or claim is stated only inside an image,
   add it with `"source": "image"` and put your exact transcription of the image's words
   (at most 30 words) in `quote`. Claims from the answer's text keep `"source": "text"` and
   must still be copied character for character from the text.

Write all records to the output path you are given, one JSON object per line, in batch
order, exactly one per `n`. Reply with only: records written, any `n` not processed and
why, and images opened.
