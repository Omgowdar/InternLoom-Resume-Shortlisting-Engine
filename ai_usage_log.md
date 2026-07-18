# AI Usage Log

Used Claude to scaffold the initial project structure and the four core
modules (PDF parsing, field extraction, scoring engine, CLI). Specifically:

- Generated the column-detection algorithm (widest x0-gap split) for Stage 1
  layout handling, and the OCR fallback trigger logic for scanned resumes.
- Generated the skill synonym vocabulary and the CGPA normalization regex
  patterns for the three grading scales.
- Generated the scoring weights and signal-conflict adjustment logic as a
  first draft, which we then adjusted after testing on real resumes from the
  dataset to fix false negatives on partial skill matches.
- Generated the required-vs-preferred JD parsing heuristic for Bonus C.

What we changed beyond the generated code: retuned the word-count threshold
for the "is this a scanned PDF" check after testing against the actual
dataset; added the cross-check between column-aware and plain-text word
counts to catch column-split failures on more complex layouts; adjusted
confidence rules after finding the initial version was too generous on
Partial parses.

(~180 words)
