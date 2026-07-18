# InternLoom Resume Shortlisting Engine

## Setup (under 5 minutes)

```bash
pip install -r requirements.txt --break-system-packages
# System dependency for OCR fallback (Bonus B):
sudo apt-get install tesseract-ocr   # already present on most Linux hackathon images
```

## Run

```bash
python main.py --resumes /path/to/drive_folder_local_copy --out output/
```

This produces:
- `output/sample_output.json` — full ranked shortlist + reserve list + failed-parse review, per JD
- `output/parse_quality_report.csv` — Clean/Partial/Failed status for every resume, with notes

### Custom JD (Bonus C)

```bash
python main.py --resumes ./resumes --jd "$(cat my_jd.txt)" --out output/
```

### Web UI (Bonus A)

```bash
streamlit run app.py
```

Upload resume PDFs, pick a default role or paste a raw JD, and get an
interactive table (Shortlist / Reserve / Failed Parse — color coded) with
score, confidence, parse quality, and reasoning per candidate. Export to CSV
via the download button.

## Architecture

```
main.py                    CLI entrypoint, orchestrates the pipeline
engine/parser.py           Stage 1: PDF -> raw text (column-aware, OCR fallback)
engine/extract_fields.py   Stage 1: raw text -> structured fields, CGPA normalization
engine/jd_parser.py        Bonus C: raw JD text -> structured JD
engine/jds.py              Default 5 JDs (Section 6 of problem statement)
engine/score_engine.py     Stage 2: scoring, confidence, conflict resolution, slot awareness
```

Every resume in the input folder appears in the output — either scored, or in
`failed_parse_review` with a note explaining why (never silently dropped).

See `design_decisions.md` for how each of the four Tricky Parts was handled,
and `ai_usage_log.md` for AI tool usage.
