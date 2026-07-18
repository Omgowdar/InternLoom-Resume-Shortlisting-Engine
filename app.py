"""
Bonus A — Web Interface.
Run with: streamlit run app.py

Lets a recruiter:
  - upload a folder (multi-file) or single PDF resume
  - paste a JD (or pick one of the 5 defaults)
  - see an interactive shortlist table: score, confidence, parse quality, reasoning
  - export the results to CSV
"""

import os
os.environ["ARROW_DEFAULT_MEMORY_POOL"] = "system"

import streamlit as st
import pandas as pd
import tempfile
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from engine.parser import parse_resume
from engine.extract_fields import extract_fields, add_synonym, SKILL_SYNONYMS
from engine.score_engine import score_candidate, shortlist_for_jd
from engine.jds import DEFAULT_JDS
from engine.jd_parser import parse_jd_text

st.set_page_config(page_title="InternLoom Shortlisting Engine", layout="wide")

# Hide the "Deploy" button and connection status in the top right
st.markdown(
    """<style>
[data-testid="stAppDeployButton"], 
[data-testid="stConnectionStatus"],
.stDeployButton,
.stConnectionStatus {
    display: none !important;
}
</style>""",
    unsafe_allow_html=True
)





st.title("InternLoom Resume Shortlisting Engine")
st.caption("Upload resumes, pick or paste a JD, get a ranked, explainable shortlist.")

# --- Session State Initialization ---
if "candidates" not in st.session_state:
    st.session_state.candidates = None
if "result" not in st.session_state:
    st.session_state.result = None
if "jd" not in st.session_state:
    st.session_state.jd = None
if "selected_candidate_file" not in st.session_state:
    st.session_state.selected_candidate_file = None
if "prev_selected_row" not in st.session_state:
    st.session_state.prev_selected_row = None



# --- Sidebar: Rerun & JD selection ---
if st.sidebar.button("🔄 Rerun Engine", use_container_width=True):
    st.rerun()

st.sidebar.header("Job Description")
jd_mode = st.sidebar.radio("JD source", ["Pick a default role", "Paste a custom JD"])

if jd_mode == "Pick a default role":
    role_names = [jd["role"] for jd in DEFAULT_JDS]
    picked = st.sidebar.selectbox("Role", role_names)
    jd = next(j for j in DEFAULT_JDS if j["role"] == picked)
else:
    raw_jd_text = st.sidebar.text_area("Paste raw JD text", height=150,
                                        placeholder="e.g. Looking for a Backend Developer. Required: Node.js, REST API, SQL. Preferred: Docker, JWT. Minimum 6.5 CGPA. 3 slots.")
    
    # State synchronization to prevent resetting manual adjustments on rerun
    if "last_raw_jd_text" not in st.session_state:
        st.session_state.last_raw_jd_text = ""
    if "custom_role" not in st.session_state:
        st.session_state.custom_role = "Custom Role"
    if "custom_slots" not in st.session_state:
        st.session_state.custom_slots = 3
    if "custom_cgpa" not in st.session_state:
        st.session_state.custom_cgpa = 6.0
    if "custom_req_skills" not in st.session_state:
        st.session_state.custom_req_skills = []
    if "custom_pref_skills" not in st.session_state:
        st.session_state.custom_pref_skills = []
        
    current_raw = raw_jd_text.strip()
    if current_raw != st.session_state.last_raw_jd_text:
        st.session_state.last_raw_jd_text = current_raw
        if current_raw:
            parsed_jd = parse_jd_text(raw_jd_text)
            st.session_state.custom_role = parsed_jd.get("role", "Custom Role")
            st.session_state.custom_slots = parsed_jd.get("slots", 3)
            st.session_state.custom_cgpa = parsed_jd.get("cgpa_min", 6.0)
            st.session_state.custom_req_skills = parsed_jd.get("required_skills", [])
            st.session_state.custom_pref_skills = parsed_jd.get("preferred_skills", [])

    st.sidebar.markdown("##### ⚙️ Adjust JD Specifications")
    
    custom_role = st.sidebar.text_input("Role Name", key="custom_role")
    custom_slots = st.sidebar.number_input("Slots (Shortlist Limit)", min_value=1, max_value=100, step=1, key="custom_slots")
    custom_cgpa = st.sidebar.number_input("Minimum CGPA", min_value=0.0, max_value=10.0, step=0.1, key="custom_cgpa")
    
    all_skills = sorted(list(SKILL_SYNONYMS.keys()))
    st.session_state.custom_req_skills = [s for s in st.session_state.custom_req_skills if s in all_skills]
    st.session_state.custom_pref_skills = [s for s in st.session_state.custom_pref_skills if s in all_skills]
    
    custom_req_skills = st.sidebar.multiselect("Required Skills", all_skills, key="custom_req_skills")
    custom_pref_skills = st.sidebar.multiselect("Preferred Skills", all_skills, key="custom_pref_skills")
    
    custom_cutoff = st.sidebar.slider("Minimum Score Cutoff", 0.0, 100.0, 70.0, step=5.0, help="Candidates scoring below this cutoff go to the Reserve list.")
    
    # Build the active JD from state
    jd = {
        "role": custom_role,
        "required_skills": custom_req_skills,
        "or_groups": [],
        "preferred_skills": custom_pref_skills,
        "cgpa_min": custom_cgpa,
        "slots": custom_slots,
        "min_score_cutoff": custom_cutoff
    }

# Auto-re-score if JD changes and candidates are loaded
if st.session_state.candidates is not None and jd is not None:
    import json
    current_jd_json = json.dumps(jd, sort_keys=True)
    session_jd_json = json.dumps(st.session_state.jd, sort_keys=True) if st.session_state.jd else ""
    
    if current_jd_json != session_jd_json:
        for c in st.session_state.candidates:
            c["score_result"] = score_candidate(c["fields"], jd, c["parse_status"])
            
        st.session_state.jd = jd
        st.session_state.result = shortlist_for_jd(st.session_state.candidates, jd)
        st.rerun()

if jd:
    with st.sidebar.expander("Parsed JD (what the engine will score against)"):
        st.json(jd)

# --- Main: resume upload ---
uploaded_files = st.file_uploader("Upload resumes (PDF, DOCX, TXT, XML, etc.)", type=["pdf", "docx", "txt", "xml"], accept_multiple_files=True)

run = st.button("Run Shortlisting Engine", type="primary", disabled=not (uploaded_files and jd))

if run:
    with tempfile.TemporaryDirectory() as tmpdir:
        candidates = []
        progress = st.progress(0.0, text="Parsing resumes...")

        for i, uf in enumerate(uploaded_files):
            path = os.path.join(tmpdir, uf.name)
            with open(path, "wb") as f:
                f.write(uf.getbuffer())

            parsed = parse_resume(path)
            fields = extract_fields(parsed.raw_text) if parsed.raw_text else {}
            score_result = score_candidate(fields, jd, parsed.parse_status)

            candidates.append({
                "file_name": parsed.file_name,
                "fields": fields,
                "parse_status": parsed.parse_status,
                "parse_notes": "; ".join(parsed.parse_notes) if isinstance(parsed.parse_notes, list) else (parsed.parse_notes or "-"),
                "used_ocr": parsed.used_ocr,
                "score_result": score_result,
            })
            progress.progress((i + 1) / len(uploaded_files), text=f"Parsed {uf.name}")

        progress.empty()
        
        # Populate session state
        st.session_state.candidates = candidates
        st.session_state.jd = jd
        st.session_state.result = shortlist_for_jd(candidates, jd)

if st.session_state.result is not None:
    result = st.session_state.result
    candidates = st.session_state.candidates

    st.subheader(f"Results — {result['role']}")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Evaluated", result["candidates_evaluated"])
    c2.metric("Shortlisted", f"{result['shortlisted']} / {result['slots']} slots")
    c3.metric("Score cutoff", result["score_cutoff_used"] or "—")
    c4.metric("Parse failures", result["parse_failures"])

    def to_row(c, bucket):
        sr = c["score_result"]
        ai_score = sr["score"]
        override_score = c["fields"].get("override_score")
        final_score = override_score if override_score is not None else ai_score
        return {
            "Bucket": bucket,
            "File": c["file_name"],
            "Name": c["fields"].get("name") or "—",
            "AI Score": ai_score,
            "Override Score": override_score if override_score is not None else "—",
            "Final Score": final_score,
            "Override Reason": c["fields"].get("override_reason") or "—",
            "Confidence": sr["confidence"] or "—",
            "Parse Quality": c["parse_status"],
            "Reasoning": " | ".join(sr["reasons"]) if sr["reasons"] else "—",
            "CGPA": c["fields"].get("cgpa_normalized"),
            "Skills": ", ".join(c["fields"].get("skills", [])) if isinstance(c["fields"].get("skills"), list) else str(c["fields"].get("skills", "")),
        }

    rows = (
        [to_row(c, "Shortlist") for c in result["shortlist"]]
        + [to_row(c, "Reserve") for c in result["reserve"]]
        + [to_row(c, "Failed Parse — Review") for c in result["failed_parse_review"]]
    )
    df = pd.DataFrame(rows)

    def highlight_bucket(row):
        # Define both background and text color to ensure readability in both dark and light themes
        styles = {
            "Shortlist": "background-color: #d4f7dc; color: #064e3b;",
            "Reserve": "background-color: #fff7d6; color: #78350f;",
            "Failed Parse — Review": "background-color: #f8d7da; color: #7f1d1d;"
        }.get(row["Bucket"], "")
        return [styles] * len(row)

    # Separate candidates for columns
    df_short = df[df["Bucket"] == "Shortlist"].drop(columns=["Bucket"])
    df_res = df[df["Bucket"] == "Reserve"].drop(columns=["Bucket"])
    df_failed = df[df["Bucket"] == "Failed Parse — Review"].drop(columns=["Bucket"])

    def highlight_shortlist(row):
        return ["background-color: #d4f7dc; color: #064e3b;"] * len(row)

    def highlight_reserve(row):
        return ["background-color: #fff7d6; color: #78350f;"] * len(row)

    def highlight_failed(row):
        return ["background-color: #f8d7da; color: #7f1d1d;"] * len(row)

    # 1. Shortlist Table
    st.markdown("### 🏆 Shortlist (Selected for Slots)")
    event_short = st.dataframe(
        df_short.style.apply(highlight_shortlist, axis=1),
        use_container_width=True,
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        key="shortlist_table"
    )
    
    csv_short = df_short.to_csv(index=False).encode("utf-8")
    st.download_button(
        "📥 Export Shortlist to CSV", 
        csv_short, 
        file_name=f"{result['role'].replace(' ', '_')}_shortlist.csv", 
        mime="text/csv", 
        key="dl_shortlist"
    )
    
    st.markdown("---")

    # 2. Reserve Table
    st.markdown("### 📋 Reserve List")
    event_res = st.dataframe(
        df_res.style.apply(highlight_reserve, axis=1),
        use_container_width=True,
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        key="reserve_table"
    )
    
    csv_res = df_res.to_csv(index=False).encode("utf-8")
    st.download_button(
        "📥 Export Reserve List to CSV", 
        csv_res, 
        file_name=f"{result['role'].replace(' ', '_')}_reserve.csv", 
        mime="text/csv", 
        key="dl_reserve"
    )
    
    st.markdown("---")

    # 3. Combined & Failed Parses
    event_failed = None
    if not df_failed.empty:
        st.markdown("### ⚠️ Failed Parses (Need Review)")
        event_failed = st.dataframe(
            df_failed.style.apply(highlight_failed, axis=1),
            use_container_width=True,
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            key="failed_table"
        )
        st.markdown("---")

    # Combined Export
    st.markdown("##### 📦 All Candidates Combined")
    csv_combined = df.to_csv(index=False).encode("utf-8")
    st.download_button(
        "📥 Export Combined List to CSV (Shortlist + Reserve)", 
        csv_combined, 
        file_name=f"{result['role'].replace(' ', '_')}_combined.csv", 
        mime="text/csv", 
        key="dl_combined",
        type="primary"
    )

    # Table click logic
    selected_cand = None
    current_row_key = None
    
    if event_short and event_short.get("selection", {}).get("rows"):
        idx = event_short["selection"]["rows"][0]
        if idx < len(result["shortlist"]):
            selected_cand = result["shortlist"][idx]
            current_row_key = f"short_{idx}"
    elif event_res and event_res.get("selection", {}).get("rows"):
        idx = event_res["selection"]["rows"][0]
        if idx < len(result["reserve"]):
            selected_cand = result["reserve"][idx]
            current_row_key = f"res_{idx}"
    elif event_failed and event_failed.get("selection", {}).get("rows"):
        idx = event_failed["selection"]["rows"][0]
        if idx < len(result["failed_parse_review"]):
            selected_cand = result["failed_parse_review"][idx]
            current_row_key = f"failed_{idx}"

    if selected_cand:
        if current_row_key != st.session_state.get("prev_selected_row"):
            st.session_state.prev_selected_row = current_row_key
            st.session_state.selected_candidate_file = selected_cand["file_name"]
            st.rerun()
    elif st.session_state.get("prev_selected_row") is not None:
        st.session_state.prev_selected_row = None

    with st.expander("Full parse quality log"):
        for c in candidates:
            st.write(f"**{c['file_name']}** — {c['parse_status']} (OCR used: {c['used_ocr']})")
            st.caption("; ".join(c["parse_notes"]) if isinstance(c["parse_notes"], list) else str(c["parse_notes"]))

    # --- Review Queue & Manual Override (Human-in-the-Loop) Panel ---
    review_candidates = []
    other_candidates = []
    for c in candidates:
        is_failed = c["parse_status"] == "Failed" or c["score_result"].get("score") is None
        is_low_or_med_conf = c["score_result"].get("confidence") in ("Low", "Medium")
        if is_failed or is_low_or_med_conf:
            review_candidates.append(c)
        else:
            other_candidates.append(c)

    st.markdown("---")
    st.subheader("📋 Candidate Review & Score Override")

    # Build the option lists
    options = []
    opt_to_cand = {}
    
    # 1. Add low-confidence/failed candidates
    for c in review_candidates:
        name = c["fields"].get("name") or "Unknown"
        conf = c["score_result"].get("confidence")
        score = c["score_result"].get("score")
        status_label = "Failed Parse" if c["parse_status"] == "Failed" or score is None else f"{conf} Conf (Score: {score})"
        label = f"⚠️ [Review Queue] {c['file_name']} — {name} ({status_label})"
        options.append(label)
        opt_to_cand[label] = c
        
    # 2. Add high-confidence candidates
    for c in other_candidates:
        name = c["fields"].get("name") or "Unknown"
        conf = c["score_result"].get("confidence")
        score = c["score_result"].get("score")
        label = f"✅ [Override Score] {c['file_name']} — {name} (High Conf - Score: {score})"
        options.append(label)
        opt_to_cand[label] = c

    if options:
        # Find default index for selectbox
        default_index = 0
        if st.session_state.get("selected_candidate_file"):
            for idx, opt in enumerate(options):
                cand = opt_to_cand[opt]
                if cand["file_name"] == st.session_state.selected_candidate_file:
                    default_index = idx
                    break

        selected_label = st.selectbox("Select candidate to edit or override", options, index=default_index)

        if selected_label:
            c = opt_to_cand[selected_label]
            
            # Helper to find key in results
            found_key = None
            for idx, cand in enumerate(result["shortlist"]):
                if cand["file_name"] == c["file_name"]:
                    found_key = f"short_{idx}"
                    break
            if not found_key:
                for idx, cand in enumerate(result["reserve"]):
                    if cand["file_name"] == c["file_name"]:
                        found_key = f"res_{idx}"
                        break
            if not found_key:
                for idx, cand in enumerate(result["failed_parse_review"]):
                    if cand["file_name"] == c["file_name"]:
                        found_key = f"failed_{idx}"
                        break
                        
            if st.session_state.get("selected_candidate_file") != c["file_name"]:
                st.session_state.selected_candidate_file = c["file_name"]
                st.session_state.prev_selected_row = found_key
                st.rerun()

            # Render editing form
            with st.form(key=f"review_form_{c['file_name']}"):
                st.write(f"✏️ **Editing/Overriding:** `{c['file_name']}`")

                # Current values
                curr_name = c["fields"].get("name") or ""
                curr_cgpa = c["fields"].get("cgpa_normalized")
                curr_cgpa_str = str(curr_cgpa) if curr_cgpa is not None else ""
                curr_skills = ", ".join(c["fields"].get("skills", [])) if isinstance(c["fields"].get("skills"), list) else str(c["fields"].get("skills", ""))
                curr_status = c["parse_status"]
                curr_override_score = c["fields"].get("override_score")
                curr_override_score_str = str(curr_override_score) if curr_override_score is not None else ""
                curr_override_reason = c["fields"].get("override_reason") or ""

                col1, col2 = st.columns(2)
                with col1:
                    new_name = st.text_input("Name", value=curr_name)
                    new_cgpa_str = st.text_input("CGPA", value=curr_cgpa_str, help="Enter a float (e.g., 8.5) or leave empty.")
                with col2:
                    status_options = ["Failed", "Partial", "Clean"]
                    default_status_idx = status_options.index(curr_status) if curr_status in status_options else 0
                    new_status = st.selectbox("Parse Status", status_options, index=default_status_idx, help="Upgrade Failed/Partial to Clean/Partial.")

                new_skills_str = st.text_area("Skills (comma-separated)", value=curr_skills)

                st.markdown("##### 💡 Teach the Engine (Active Learning)")
                col_al1, col_al2 = st.columns([1, 1])
                with col_al1:
                    canonical_options = sorted(list(SKILL_SYNONYMS.keys()))
                    al_canonical = st.selectbox("Predefined Skill (Canonical)", canonical_options, help="Select the target skill to associate the new term with.")
                with col_al2:
                    al_synonym = st.text_input("Resume Synonym/Alias", placeholder="e.g. Kubernetes, k8s, fastapi", help="Enter the word found in the resume that should map to the selected skill.")

                st.markdown("##### 🛠️ Score Override & Audit Log")
                col3, col4 = st.columns([1, 2])
                with col3:
                    new_override_score_str = st.text_input("Human Override Score (0 - 100)", value=curr_override_score_str, help="Specify a custom final score to bypass the AI score. Leave blank to use normal AI scoring.")
                with col4:
                    new_override_reason = st.text_input("Override Reason (Required if overriding score)", value=curr_override_reason, placeholder="Explain why the score was modified (e.g., Demonstrated exceptional hands-on work).")

                submit = st.form_submit_button("Save Changes & Update List", type="primary")
                if submit:
                    # Process CGPA
                    try:
                        new_cgpa = float(new_cgpa_str) if new_cgpa_str.strip() else None
                    except ValueError:
                        st.error("Please enter a valid numeric CGPA (e.g. 8.5) or leave it blank.")
                        st.stop()

                    # Process skills
                    new_skills = [s.strip() for s in new_skills_str.split(",") if s.strip()]

                    # Process Active Learning synonym addition
                    if al_synonym.strip():
                        added = add_synonym(al_canonical, al_synonym)
                        if added:
                            st.toast(f"💡 Taught the engine: '{al_synonym}' is a synonym for '{al_canonical}'!")
                            # If the recruiter confirmed this mapping, automatically add the canonical skill
                            # to the current candidate's parsed skills so it is matched immediately.
                            if al_canonical.lower() not in [s.lower() for s in new_skills]:
                                new_skills.append(al_canonical)


                    # Process score override
                    override_score = None
                    if new_override_score_str.strip():
                        try:
                            override_score = float(new_override_score_str)
                            if not (0 <= override_score <= 100):
                                st.error("Override score must be between 0 and 100.")
                                st.stop()
                        except ValueError:
                            st.error("Please enter a valid numeric score (0 - 100).")
                            st.stop()

                    # Process override reason
                    override_reason = new_override_reason.strip()
                    if override_score is not None and not override_reason:
                        st.error("⚠️ An override reason is required to adjust the score.")
                        st.stop()

                    # Update candidate in st.session_state.candidates
                    for orig_cand in st.session_state.candidates:
                        if orig_cand["file_name"] == c["file_name"]:
                            orig_cand["fields"]["name"] = new_name
                            orig_cand["fields"]["cgpa_normalized"] = new_cgpa
                            orig_cand["fields"]["skills"] = new_skills
                            orig_cand["parse_status"] = new_status
                            
                            # Save override fields
                            orig_cand["fields"]["override_score"] = override_score
                            orig_cand["fields"]["override_reason"] = override_reason if override_score is not None else None

                            # Clear/set notes
                            if isinstance(orig_cand["parse_notes"], str):
                                notes_list = [orig_cand["parse_notes"]]
                            elif isinstance(orig_cand["parse_notes"], list):
                                notes_list = orig_cand["parse_notes"]
                            else:
                                notes_list = []
                                
                            if new_status != "Failed" and c["parse_status"] == "Failed":
                                notes_list = ["Manually corrected by recruiter."]
                            
                            if "Manually verified by recruiter" not in notes_list:
                                notes_list.append("Manually verified by recruiter.")
                            orig_cand["parse_notes"] = notes_list

                            # Re-score
                            new_score_result = score_candidate(orig_cand["fields"], st.session_state.jd, new_status)
                            
                            # Upgrade confidence because human reviewed it
                            if new_status != "Failed":
                                new_score_result["confidence"] = "High"
                                ver_reason = "Manually verified by recruiter"
                                if override_score is not None:
                                    ver_reason += f" (Score overridden to {override_score})"
                                new_score_result["reasons"] = [ver_reason] + [r for r in new_score_result["reasons"] if r != "—"][:2]
                            
                            orig_cand["score_result"] = new_score_result
                            break

                    # Re-calculate shortlist and rerun
                    new_result = shortlist_for_jd(st.session_state.candidates, st.session_state.jd)
                    st.session_state.result = new_result
                    
                    # Update prev_selected_row to the candidate's new position key
                    found_key = None
                    for idx, cand in enumerate(new_result["shortlist"]):
                        if cand["file_name"] == c["file_name"]:
                            found_key = f"short_{idx}"
                            break
                    if not found_key:
                        for idx, cand in enumerate(new_result["reserve"]):
                            if cand["file_name"] == c["file_name"]:
                                found_key = f"res_{idx}"
                                break
                    if not found_key:
                        for idx, cand in enumerate(new_result["failed_parse_review"]):
                            if cand["file_name"] == c["file_name"]:
                                found_key = f"failed_{idx}"
                                break
                    st.session_state.prev_selected_row = found_key

                    st.success(f"Successfully updated and re-scored {new_name or c['file_name']}!")
                    st.rerun()
    else:
        st.success("🎉 No candidates currently require review! All uploaded resumes parsed successfully with High confidence.")

else:
    if not uploaded_files:
        st.info("Upload one or more resumes to get started.")
    elif not jd:
        st.info("Provide a JD (pick a default role or paste custom text) to get started.")
