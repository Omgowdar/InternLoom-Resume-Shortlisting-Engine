#!/usr/bin/env python3
"""
InternLoom Resume Shortlisting Engine — CLI entrypoint.

Usage:
    python main.py --resumes /path/to/resume/folder --out output/
    python main.py --resumes /path/to/resume/folder --jd "raw JD text" --out output/

If --jd is not passed, scores against all 5 default JDs (engine/jds.py).
"""

import argparse
import json
import os
import sys
import glob

sys.path.insert(0, os.path.dirname(__file__))

from engine.parser import parse_resume
from engine.extract_fields import extract_fields
from engine.score_engine import score_candidate, shortlist_for_jd
from engine.jds import DEFAULT_JDS


def run_pipeline(resume_folder: str, jds: list, out_dir: str):
    os.makedirs(out_dir, exist_ok=True)
    supported_exts = ("*.pdf", "*.docx", "*.txt", "*.xml")
    file_paths = []
    for ext in supported_exts:
        file_paths.extend(glob.glob(os.path.join(resume_folder, ext)))
    file_paths = sorted(file_paths)

    if not file_paths:
        print(f"No resume files found in {resume_folder}", file=sys.stderr)
        sys.exit(1)

    parsed_candidates = []
    parse_report_lines = ["file_name,parse_status,word_count,used_ocr,notes"]

    for path in file_paths:
        parsed = parse_resume(path)
        fields = extract_fields(parsed.raw_text) if parsed.raw_text else {}
        parsed_candidates.append({
            "file_name": parsed.file_name,
            "parse_status": parsed.parse_status,
            "fields": fields,
        })
        notes = "; ".join(parsed.parse_notes).replace(",", ";") or "-"
        parse_report_lines.append(
            f"{parsed.file_name},{parsed.parse_status},{parsed.word_count},{parsed.used_ocr},{notes}"
        )
        print(f"  parsed {parsed.file_name}: {parsed.parse_status} ({parsed.word_count} words, ocr={parsed.used_ocr})")

    with open(os.path.join(out_dir, "parse_quality_report.csv"), "w") as f:
        f.write("\n".join(parse_report_lines))

    all_jd_results = []
    for jd in jds:
        jd_candidates = []
        for cand in parsed_candidates:
            score_result = score_candidate(cand["fields"], jd, cand["parse_status"])
            jd_candidates.append({
                "file_name": cand["file_name"],
                "fields": cand["fields"],
                "parse_status": cand["parse_status"],
                "score_result": score_result,
            })
        result = shortlist_for_jd(jd_candidates, jd)
        all_jd_results.append(result)
        print(f"\n[{jd['role']}] evaluated={result['candidates_evaluated']} "
              f"shortlisted={result['shortlisted']} cutoff={result['score_cutoff_used']} "
              f"parse_failures={result['parse_failures']}")

    out_path = os.path.join(out_dir, "sample_output.json")
    with open(out_path, "w") as f:
        json.dump(all_jd_results, f, indent=2, default=str)

    print(f"\nFull output written to {out_path}")
    print(f"Parse quality report written to {os.path.join(out_dir, 'parse_quality_report.csv')}")


def main():
    ap = argparse.ArgumentParser(description="InternLoom Resume Shortlisting Engine")
    ap.add_argument("--resumes", required=True, help="Path to folder of resume PDFs")
    ap.add_argument("--out", default="output", help="Output directory")
    ap.add_argument("--jd", default=None, help="Raw text of a single custom JD (Bonus C). If omitted, uses all 5 default JDs.")
    args = ap.parse_args()

    jds = DEFAULT_JDS
    if args.jd:
        from engine.jd_parser import parse_jd_text
        jds = [parse_jd_text(args.jd)]

    run_pipeline(args.resumes, jds, args.out)


if __name__ == "__main__":
    main()
