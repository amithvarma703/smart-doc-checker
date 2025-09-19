
import streamlit as st
from io import BytesIO
import re
from collections import defaultdict
import tempfile
import os

try:
    import fitz  # PyMuPDF
except Exception:
    fitz = None

try:
    import docx
except Exception:
    docx = None

st.set_page_config(page_title="Smart Doc Checker - Prototype", layout="wide")

st.title("Smart Doc Checker — Prototype")
st.markdown("""
An MVP prototype that extracts simple rules (numbers, durations, password lengths, percentages)
from uploaded documents and flags potential contradictions across documents.
""")

uploaded_files = st.file_uploader("Upload documents (PDF, DOCX, TXT) — upload 2 or 3 files", accept_multiple_files=True)

def extract_text_from_pdf_bytes(data: bytes):
    text = ""
    if fitz is not None:
        try:
            doc = fitz.open(stream=data, filetype="pdf")
            for page in doc:
                text += page.get_text()
            return text
        except Exception as e:
            return ""
    else:
        return ""

def extract_text_from_docx_bytes(data: bytes):
    text = ""
    try:
        import docx
        with tempfile.NamedTemporaryFile(delete=False, suffix=".docx") as t:
            t.write(data)
            t.flush()
            d = docx.Document(t.name)
            for p in d.paragraphs:
                text += p.text + "\n"
        return text
    except Exception:
        return ""

def extract_text_from_txt_bytes(data: bytes):
    try:
        return data.decode(errors="ignore")
    except Exception:
        return ""

def extract_text(file):
    name = file.name.lower()
    data = file.read()
    if name.endswith(".pdf"):
        return extract_text_from_pdf_bytes(data)
    if name.endswith(".docx") or name.endswith(".doc"):
        return extract_text_from_docx_bytes(data)
    if name.endswith(".txt"):
        return extract_text_from_txt_bytes(data)
    # fallback: try decode
    return data.decode(errors="ignore")

# Simple rule extractors using regex
number_patterns = [
    (r"(\d{4}-\d{2}-\d{2})", "date_iso"),
    (r"\b(\d{1,2}\s*(?:days?|weeks?|months?|years?))\b", "duration"),
    (r"\b(\d{1,3}\s*%|\d{1,3}\s*percent)\b", "percentage"),
    (r"\bminimum password length of (\d{1,3})\b", "password_len"),
    (r"\bpassword (?:length|must be)[:\s]*?(\d{1,3})\b", "password_len"),
    (r"\b(\d{1,3})\s*(?:characters|char)\b", "password_len_chars"),
    (r"\bnotice period[:\s]*(\d{1,3}\s*(?:days?|weeks?|months?))\b", "notice"),
    (r"\bnotice[:\s]*(\d{1,3}\s*(?:days?|weeks?|months?))\b", "notice2"),
    (r"\bretention[:\s]*(\d{1,3}\s*(?:days?|weeks?|months?|years?))\b", "retention"),
    (r"\bretain(?:ed)? for[:\s]*(\d{1,3}\s*(?:days?|weeks?|months?|years?))\b", "retention2"),
    (r"\b(\d{1,3})\s*GB\b", "size_gb"),
]

# More generic numeric captures like "8 characters", "12 chars"
generic_numeric_patterns = [
    (r"\b(\d{1,3})\s*(characters|chars|digits)\b", "chars"),
    (r"\b(\d{1,3})\s*(?:days?|weeks?|months?|years?)\b", "duration_generic"),
    (r"\b(\d{1,3})\s*%\b", "percentage_generic"),
]

def find_matches(text):
    findings = []
    for pat, label in number_patterns + generic_numeric_patterns:
        for m in re.finditer(pat, text, flags=re.IGNORECASE):
            findings.append((label, m.group(0).strip(), m.start(), m.group(1) if m.groups() else m.group(0)))
    return findings

def normalize_value(label, raw_val):
    # returns a tuple (kind, normalized_value) for comparison
    v = raw_val.lower()
    # Extract first number
    num_match = re.search(r"(\d{1,4})", v)
    num = int(num_match.group(1)) if num_match else None
    if "date_iso" == label:
        return ("date", v)
    if "percentage" in label or "%" in v or "percent" in v:
        return ("percentage", num)
    if "password" in label or "chars" in label:
        return ("password_len", num)
    if "notice" in label or "retention" in label or "duration" in label:
        # convert to days for rough comparison
        if "day" in v:
            mult = 1
        elif "week" in v:
            mult = 7
        elif "month" in v:
            mult = 30
        elif "year" in v:
            mult = 365
        else:
            mult = 1
        if num is None:
            return ("duration", None)
        return ("duration_days", num * mult)
    if "size_gb" in label:
        return ("size_gb", num)
    return (label, num)

def compare_findings(all_findings):
    # all_findings: dict filename -> list of (label, raw, start, group)
    normalized = defaultdict(list)
    for fname, items in all_findings.items():
        for label, raw, start, group in items:
            kind, val = normalize_value(label, raw)
            normalized[kind].append((fname, raw, val))
    # detect contradictions: same kind but different val across files
    contradictions = []
    for kind, entries in normalized.items():
        vals = set([e[2] for e in entries])
        if len(vals) > 1:
            contradictions.append((kind, entries))
    return contradictions

if uploaded_files and len(uploaded_files) >= 2:
    st.sidebar.markdown("### Files uploaded")
    for f in uploaded_files:
        st.sidebar.write(f.name)

    with st.spinner("Extracting text and scanning..."):
        all_text = {}
        all_findings = {}
        for f in uploaded_files:
            text = extract_text(f)
            all_text[f.name] = text
            matches = find_matches(text)
            all_findings[f.name] = matches

    st.header("Detected rule-like statements per document")
    for fname, matches in all_findings.items():
        st.subheader(fname)
        if not matches:
            st.write("No numeric/rule-like patterns detected.")
        else:
            for label, raw, start, group in matches:
                st.write(f"- **{raw}**  _(pattern: {label})_")

    contradictions = compare_findings(all_findings)
    st.header("Potential Contradictions")
    if not contradictions:
        st.success("No obvious contradictions detected by the prototype's heuristics.")
    else:
        for kind, entries in contradictions:
            st.error(f"Contradiction type: **{kind}**")
            for fname, raw, val in entries:
                st.write(f"- {fname}: **{raw}** (norm: {val})")
            st.markdown("**Suggested action:** Review the documents listed and standardize the value. Example: choose the strongest security baseline (higher password length, longer notice/retention if policy requires).")

    st.header("Generate Report")
    if st.button("Download simple report (TXT)"):
        lines = []
        lines.append("Smart Doc Checker - Generated Report\n")
        lines.append("Uploaded files:\n")
        for f in uploaded_files:
            lines.append(f"- " + f.name + "\n")
        lines.append("\nDetected statements:\n")
        for fname, matches in all_findings.items():
            lines.append(f"\n{fname}\n")
            for label, raw, start, group in matches:
                lines.append(f"- {raw} (pattern: {label})\n")
        lines.append("\nPotential contradictions:\n")
        if not contradictions:
            lines.append("None detected by heuristics.\n")
        else:
            for kind, entries in contradictions:
                lines.append(f"\nContradiction: {kind}\n")
                for fname, raw, val in entries:
                    lines.append(f"- {fname}: {raw} (norm: {val})\n")
                lines.append("Suggested action: standardize to a single value (pick the stronger security baseline).\n")
        report_bytes = "\\n".join(lines).encode()
        st.download_button("Download report as TXT", data=report_bytes, file_name="smart_doc_checker_report.txt")
else:
    st.info("Upload at least 2 documents to run the checker. This prototype focuses on extracting numeric/rule-like patterns (durations, password lengths, percentages) to find obvious contradictions.")
