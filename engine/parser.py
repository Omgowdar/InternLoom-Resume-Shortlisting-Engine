"""
Stage 1 — PDF Parsing & Data Extraction.

Design decision (Tricky Part 1 — column layout):
We use PyMuPDF's bounding-box word extraction (page.get_text("words")) rather
than plain page.get_text("text"). Each word comes with an (x0, y0, x1, y1) box.
We cluster words into columns by x0 position (k-means-lite: split at the widest
horizontal gap in the x0 histogram), then within each column sort top-to-bottom,
left-to-right, and concatenate columns left-to-right. This recovers correct
reading order for standard 2-column resumes without needing an LLM call per
resume (cheap, deterministic — see Bonus D notes in design_decisions.md).
Known failure case: resumes with >2 columns, or columns that aren't cleanly
x-separated (diagonal/overlapping text boxes from some Canva templates) can
still interleave. We detect this by checking if the fallback plain-text
extraction and the column-aware extraction diverge wildly in word count; if so
we flag the resume Partial rather than Clean.

Design decision (Tricky Part 2 — scanned resumes):
If page.get_text("words") returns fewer than MIN_WORDS_BEFORE_OCR words across
the whole document, we treat it as an image-only PDF and fall back to OCR via
pytesseract on a rasterized (300 DPI) render of each page. If pytesseract isn't
installed/available, we flag the resume as Failed Parse with a clear reason
instead of crashing (Bonus B implements the automatic version of this).
"""

import fitz  # PyMuPDF
import re
from dataclasses import dataclass, field

MIN_WORDS_BEFORE_OCR = 25  # below this, assume image-only PDF


@dataclass
class ParsedResume:
    file_name: str
    raw_text: str = ""
    parse_status: str = "Failed"   # Clean / Partial / Failed
    parse_notes: list = field(default_factory=list)
    used_ocr: bool = False
    word_count: int = 0


def _cluster_columns(words, gap_threshold=40):
    """
    words: list of (x0, y0, x1, y1, text, block, line, word_no) from PyMuPDF.
    Returns list of column word-lists, ordered left-to-right.
    Splits at the single widest gap in sorted x0 values IF that gap exceeds
    gap_threshold pts and produces two non-trivial groups (each >15% of words).
    Only ever splits into 2 columns (covers the vast majority of resume layouts
    described in the dataset; see design_decisions.md for the 3+ column caveat).
    """
    if not words:
        return []
    xs = sorted(w[0] for w in words)
    best_gap, best_split = 0, None
    for i in range(1, len(xs)):
        gap = xs[i] - xs[i - 1]
        if gap > best_gap:
            best_gap, best_split = gap, xs[i]

    if best_gap < gap_threshold:
        return [words]  # single column

    left = [w for w in words if w[0] < best_split]
    right = [w for w in words if w[0] >= best_split]
    if len(left) < 0.15 * len(words) or len(right) < 0.15 * len(words):
        return [words]  # lopsided split -> probably not real columns
    return [left, right]


def _words_to_text(words):
    """Sort a column's words top-to-bottom, left-to-right, group into lines by y."""
    words = sorted(words, key=lambda w: (round(w[1] / 3), w[0]))  # bucket y to ~3pt rows
    lines, current_y, current_line = [], None, []
    for w in words:
        y_bucket = round(w[1] / 3)
        if current_y is None or y_bucket == current_y:
            current_line.append(w)
        else:
            lines.append(" ".join(x[4] for x in sorted(current_line, key=lambda t: t[0])))
            current_line = [w]
        current_y = y_bucket
    if current_line:
        lines.append(" ".join(x[4] for x in sorted(current_line, key=lambda t: t[0])))
    return "\n".join(lines)


def extract_text_column_aware(doc) -> str:
    page_texts = []
    for page in doc:
        words = page.get_text("words")  # (x0,y0,x1,y1,"word",block,line,word_no)
        columns = _cluster_columns(words)
        col_texts = [_words_to_text(col) for col in columns]
        page_texts.append("\n\n".join(col_texts))
    return "\n\n".join(page_texts)


def ocr_pdf(doc, file_name, notes) -> str:
    try:
        import pytesseract
        from PIL import Image
        import io
    except ImportError:
        notes.append("OCR libraries (pytesseract/PIL) not available in environment.")
        return ""

    text_parts = []
    for page in doc:
        pix = page.get_pixmap(dpi=300)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        try:
            text_parts.append(pytesseract.image_to_string(img))
        except Exception as e:
            notes.append(f"OCR failed on a page: {e}")
    return "\n".join(text_parts)


def parse_pdf(path: str) -> ParsedResume:
    file_name = path.split("/")[-1]
    result = ParsedResume(file_name=file_name)

    try:
        doc = fitz.open(path)
    except Exception as e:
        result.parse_status = "Failed"
        result.parse_notes.append(f"Could not open PDF: {e}")
        return result

    try:
        text = extract_text_column_aware(doc)
        word_count = len(text.split())

        if word_count < MIN_WORDS_BEFORE_OCR:
            # Likely a scanned / image-only resume (Tricky Part 2)
            result.parse_notes.append(
                f"Only {word_count} words extracted via text layer — treating as scanned/image PDF, attempting OCR."
            )
            ocr_text = ocr_pdf(doc, file_name, result.parse_notes)
            ocr_word_count = len(ocr_text.split())
            if ocr_word_count >= MIN_WORDS_BEFORE_OCR:
                result.raw_text = ocr_text
                result.word_count = ocr_word_count
                result.used_ocr = True
                result.parse_status = "Partial"  # OCR text is noisier -> never Clean
                result.parse_notes.append(f"Recovered {ocr_word_count} words via OCR (300 DPI).")
            else:
                result.parse_status = "Failed"
                result.parse_notes.append(
                    "OCR did not recover sufficient text. Flagging as Failed Parse — recommend human review."
                )
                result.raw_text = text + "\n" + ocr_text
                result.word_count = word_count + ocr_word_count
        else:
            result.raw_text = text
            result.word_count = word_count
            result.parse_status = "Clean"

            # Sanity check against plain extraction to catch column-merge failures
            plain = "".join(page.get_text("text") for page in doc)
            plain_wc = len(plain.split())
            if plain_wc and abs(word_count - plain_wc) / plain_wc > 0.35:
                result.parse_status = "Partial"
                result.parse_notes.append(
                    "Column-aware and plain-text word counts diverge significantly — "
                    "layout may be more complex than 2 columns. Flagged Partial for confidence downgrade."
                )
    except Exception as e:
        result.parse_status = "Failed"
        result.parse_notes.append(f"Unhandled extraction error: {e}")
    finally:
        doc.close()

    return result


def parse_docx(path: str) -> ParsedResume:
    file_name = path.split("/")[-1]
    result = ParsedResume(file_name=file_name)
    try:
        import docx
        doc = docx.Document(path)
        
        # Extract paragraph text
        paragraphs_text = [p.text for p in doc.paragraphs]
        
        # Extract table cell text
        tables_text = []
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    tables_text.append(cell.text)
                    
        # Combine all texts
        all_text = "\n".join(paragraphs_text + tables_text)
        result.raw_text = all_text
        result.word_count = len(all_text.split())
        result.parse_status = "Clean"
    except Exception as e:
        result.parse_status = "Failed"
        result.parse_notes.append(f"Could not parse DOCX: {e}")
    return result


def parse_text_file(path: str) -> ParsedResume:
    file_name = path.split("/")[-1]
    result = ParsedResume(file_name=file_name)
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read()
        result.raw_text = text
        result.word_count = len(text.split())
        result.parse_status = "Clean"
    except Exception as e:
        result.parse_status = "Failed"
        result.parse_notes.append(f"Could not read text file: {e}")
    return result


def parse_resume(path: str) -> ParsedResume:
    file_name = path.split("/")[-1]
    ext = file_name.split(".")[-1].lower() if "." in file_name else ""
    
    if ext == "pdf":
        return parse_pdf(path)
    elif ext == "docx":
        return parse_docx(path)
    elif ext in ["txt", "xml", "json", "html"]:
        return parse_text_file(path)
    else:
        # Fallback to reading as text if possible
        return parse_text_file(path)

