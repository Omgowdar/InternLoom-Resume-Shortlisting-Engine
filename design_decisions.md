# Design Decisions

## Tricky Part 1 — PDF Layout Chaos (multi-column)

We use PyMuPDF's `page.get_text("words")`, which returns every word with its
bounding box, rather than the reading-order `"text"` mode. For each page, we
find the single widest gap in the sorted x0 (left-edge) positions of all
words. If that gap exceeds a threshold and produces two reasonably balanced
groups, we treat it as a 2-column layout, split the words into left/right
groups, sort each group top-to-bottom, and concatenate left-column text before
right-column text. This is cheap, deterministic, and needs no LLM call, which
matters because we run it on every page of every resume.

**Known failure cases:** resumes with 3+ columns, or where columns aren't
cleanly x-separated (some Canva templates use overlapping floating text
boxes). We catch most of these indirectly: we also run plain reading-order
extraction as a cross-check, and if the two extractions' word counts diverge
by more than 35%, we downgrade the parse from Clean to Partial rather than
silently trusting a possibly-garbled column split.

## Tricky Part 2 — The Scanned Resume

If column-aware text extraction yields fewer than 25 words across the whole
document, we treat the PDF as image-only. We rasterize each page at 300 DPI
and run `pytesseract` OCR on it. If OCR recovers enough words, the resume is
marked **Partial** (never Clean — OCR is inherently noisier than a text
layer) and scored with that caveat baked into confidence. If OCR is
unavailable or still returns too little text, the resume is marked **Failed
Parse** with an explicit reason, and produces no score — only a
recommendation for human review, per the spec's hard rule.

## Tricky Part 3 — Skill Extraction from Unstructured Text

Rather than looking for a "Skills" section header, we search the **entire**
raw resume text against a ~30-term vocabulary with a synonym map (e.g.
"React.js" / "ReactJS" / "React" all map to one canonical skill), so a skill
mentioned only inside a project description or certification title is still
caught. This is fast and deterministic but rigid: it will miss skills phrased
in ways not in the vocabulary (obscure or very new libraries/frameworks).
Implicit matches (e.g. a project that clearly used REST APIs without ever
saying the words) are handled by a lighter heuristic in the scoring layer,
flagged explicitly as Low-confidence inferred matches rather than treated the
same as an exact match.

## Tricky Part 4 — Parse Quality Affects Score Confidence

This is enforced as a hard rule, not a heuristic: a **Partial** parse caps
confidence at Medium regardless of how strong the extracted signal looks
(since we know we're missing ~part of the picture). A **Failed** parse
produces no score at all — only a flag and a human-review recommendation.
Only a **Clean** parse can earn High confidence, and even then only when the
skill match is unambiguous (all-or-nothing on required skills) and CGPA was
extracted without ambiguity.

## Signal Conflict Resolution (Section 4.2)

We apply bounded adjustments (max ±10 of the 100-point score) on top of the
base weighted score: high CGPA with zero listed projects is scored down
slightly (academic strength, unproven practical skill); low CGPA offset by
real project/experience evidence is scored up slightly; a strong skill match
on a non-CS degree is flagged and scored down slightly for review rather than
excluded. All adjustments are logged into the per-candidate reasoning
bullets, not applied silently.
