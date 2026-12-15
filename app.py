import io
import json
import os
import re
import shutil
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from html import escape
from pathlib import Path
from typing import Any, Dict, List

# Reconfigure stdout/stderr to UTF-8 to prevent Windows terminal encoding errors
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agents.decision_agent import make_decision
from agents.extraction_agent import extract_invoice_data
from agents.ocr_agent import extract_text, is_ocr_error
from agents.validation_agent import validate_invoice

INVOICE_DIR = PROJECT_ROOT / "data" / "invoices"
BATCH_INVOICE_DIR = INVOICE_DIR / "batch"
OUTPUT_DIR = PROJECT_ROOT / "data" / "output"
BATCH_OUTPUT_DIR = OUTPUT_DIR / "batch"

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp"}
EXCEL_CSV_EXTENSIONS = {".xlsx", ".xls", ".xlsm", ".csv"}
OPTIONAL_FIELDS = {"billed_to.address", "subtotal", "tax"}


def inject_styles() -> None:
    st.markdown(
        """
        <style>
            @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600&display=swap');

            .stApp {
                background: radial-gradient(circle at 15% 15%, rgba(99, 102, 241, 0.18), transparent 45%),
                            radial-gradient(circle at 85% 85%, rgba(14, 165, 233, 0.18), transparent 45%),
                            #0b0f17;
                color: #f8fafc;
                font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
            }

            .block-container {
                max-width: 1440px;
                padding-top: 2rem;
                padding-bottom: 4rem;
            }

            h1, h2, h3, h4, h5, h6 {
                color: #ffffff !important;
                font-weight: 700 !important;
                letter-spacing: -0.01em;
            }

            p, span, label, li {
                color: #e2e8f0;
                font-size: 0.95rem;
            }

            [data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li {
                color: #e2e8f0 !important;
            }

            label, [data-testid="stWidgetLabel"] label, .stRadio label, .stSelectbox label, .stMultiSelect label {
                color: #ffffff !important;
                font-weight: 700 !important;
                font-size: 0.95rem !important;
            }

            [data-testid="stSidebar"] {
                background: #0f172a !important;
                border-right: 1px solid rgba(255, 255, 255, 0.12) !important;
            }

            [data-testid="stSidebar"] *, [data-testid="stSidebar"] p, [data-testid="stSidebar"] span, [data-testid="stSidebar"] label {
                color: #e2e8f0 !important;
            }

            [data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 {
                color: #ffffff !important;
            }

            .app-header {
                background: linear-gradient(135deg, rgba(15, 23, 42, 0.95) 0%, rgba(30, 27, 75, 0.85) 50%, rgba(15, 23, 42, 0.95) 100%);
                border: 1px solid rgba(99, 102, 241, 0.4);
                border-radius: 16px;
                padding: 2rem 2.5rem;
                margin-bottom: 2rem;
                backdrop-filter: blur(16px);
                box-shadow: 0 12px 35px -10px rgba(0, 0, 0, 0.7);
            }

            .eyebrow {
                display: inline-flex;
                align-items: center;
                gap: 6px;
                background: rgba(56, 189, 248, 0.18);
                border: 1px solid #38bdf8;
                color: #38bdf8;
                font-size: 0.8rem;
                font-weight: 800;
                letter-spacing: 0.08em;
                text-transform: uppercase;
                padding: 5px 14px;
                border-radius: 999px;
                margin-bottom: 0.8rem;
            }

            .app-title {
                background: linear-gradient(135deg, #ffffff 0%, #e2e8f0 60%, #cbd5e1 100%);
                -webkit-background-clip: text;
                -webkit-text-fill-color: transparent;
                font-size: 2.4rem;
                font-weight: 800;
                margin: 0 0 0.5rem 0;
                letter-spacing: -0.02em;
            }

            .app-subtitle {
                color: #cbd5e1;
                font-size: 1.08rem;
                line-height: 1.6;
                margin: 0;
                max-width: 880px;
            }

            .status-banner {
                border-radius: 14px;
                padding: 1.25rem 1.5rem;
                margin: 1rem 0 1.25rem 0;
                backdrop-filter: blur(12px);
            }

            .status-good {
                background: rgba(16, 185, 129, 0.18);
                border: 1.5px solid #10b981;
                box-shadow: 0 4px 20px rgba(16, 185, 129, 0.2);
            }

            .status-bad {
                background: rgba(244, 63, 94, 0.18);
                border: 1.5px solid #f43f5e;
                box-shadow: 0 4px 20px rgba(244, 63, 94, 0.2);
            }

            .status-warn {
                background: rgba(245, 158, 11, 0.18);
                border: 1.5px solid #f59e0b;
                box-shadow: 0 4px 20px rgba(245, 158, 11, 0.2);
            }

            .status-title {
                font-size: 1.2rem;
                font-weight: 800;
                margin-bottom: 0.35rem;
                color: #ffffff;
            }

            .status-copy {
                color: #f1f5f9;
                font-size: 1rem;
                line-height: 1.5;
                margin: 0;
            }

            .badge-row {
                display: flex;
                flex-wrap: wrap;
                gap: 0.6rem;
                margin: 0.6rem 0 1.2rem;
            }

            .badge {
                border-radius: 999px;
                font-size: 0.82rem;
                font-weight: 800;
                padding: 0.4rem 0.9rem;
                letter-spacing: 0.02em;
            }

            .badge-good {
                background: rgba(16, 185, 129, 0.25);
                border: 1.5px solid #10b981;
                color: #6ee7b7;
            }

            .badge-bad {
                background: rgba(244, 63, 94, 0.25);
                border: 1.5px solid #f43f5e;
                color: #fda4af;
            }

            .badge-neutral {
                background: rgba(148, 163, 184, 0.2);
                border: 1.5px solid #94a3b8;
                color: #f1f5f9;
            }

            .pipeline-step {
                background: #1e293b;
                border-left: 4px solid #6366f1;
                border-radius: 0 10px 10px 0;
                margin: 0.75rem 0;
                padding: 0.85rem 1.1rem;
                transition: all 0.2s ease;
            }

            .pipeline-step:hover {
                background: rgba(99, 102, 241, 0.25);
                border-left-color: #38bdf8;
                transform: translateX(4px);
            }

            .pipeline-step strong {
                color: #ffffff;
                font-size: 0.98rem;
                font-weight: 700;
                display: block;
            }

            .pipeline-step span {
                color: #cbd5e1;
                font-size: 0.85rem;
                display: block;
                margin-top: 0.2rem;
            }

            button[data-baseweb="tab"] {
                color: #cbd5e1 !important;
                font-weight: 600 !important;
                font-size: 1rem !important;
                padding: 0.6rem 1.2rem !important;
            }

            button[data-baseweb="tab"][aria-selected="true"] {
                color: #38bdf8 !important;
                font-weight: 800 !important;
                border-bottom: 3px solid #38bdf8 !important;
            }

            [data-testid="stFileUploader"] {
                background: rgba(30, 41, 59, 0.6);
                border: 2px dashed rgba(99, 102, 241, 0.5);
                border-radius: 14px;
                padding: 1.2rem;
                transition: all 0.2s ease;
            }

            [data-testid="stFileUploader"]:hover {
                border-color: #38bdf8;
                background: rgba(56, 189, 248, 0.08);
            }

            [data-testid="stFileUploader"] span, [data-testid="stFileUploader"] small {
                color: #e2e8f0 !important;
                font-weight: 600 !important;
            }

            .stButton > button {
                background: linear-gradient(135deg, #6366f1 0%, #4f46e5 50%, #0284c7 100%);
                border: none;
                border-radius: 10px;
                color: #ffffff !important;
                font-weight: 800 !important;
                font-size: 1rem;
                padding: 0.75rem 1.6rem;
                box-shadow: 0 4px 15px rgba(99, 102, 241, 0.4);
                transition: all 0.2s ease;
            }

            .stButton > button:hover {
                transform: translateY(-2px);
                box-shadow: 0 8px 25px rgba(99, 102, 241, 0.6);
                color: #ffffff !important;
            }

            .streamlit-expanderHeader, [data-testid="stExpander"] details summary {
                background: #1e293b !important;
                color: #ffffff !important;
                font-weight: 700 !important;
                border-radius: 10px !important;
                border: 1px solid rgba(255, 255, 255, 0.12) !important;
            }

            div[data-testid="stDataFrame"] {
                border: 1px solid rgba(255, 255, 255, 0.15);
                border-radius: 12px;
                overflow: hidden;
            }

            pre, code, div[data-testid="stJson"] {
                background: #0f172a !important;
                color: #38bdf8 !important;
                border: 1px solid rgba(255, 255, 255, 0.12) !important;
                border-radius: 10px !important;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )


def ensure_directories() -> None:
    INVOICE_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    BATCH_INVOICE_DIR.mkdir(parents=True, exist_ok=True)
    BATCH_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def display_value(value: Any, fallback: str = "-") -> str:
    if value is None or value == "":
        return fallback
    return str(value)


def safe_file_stem(filename: str) -> str:
    """Create a collision-safe stem including extension so same-stem files never overwrite."""
    p = Path(filename)
    ext_tag = p.suffix.lower().lstrip(".") or "file"
    clean_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", p.stem).strip("_") or "invoice"
    return f"{clean_stem}_{ext_tag}"


def parse_invoice_payload(raw_payload: Any) -> dict:
    if isinstance(raw_payload, dict):
        return raw_payload

    text = str(raw_payload).strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()

    if not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]

    try:
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            return {"extraction_error": "Expected a JSON object from extraction", "raw": text[:500]}
        return parsed
    except (json.JSONDecodeError, ValueError) as exc:
        return {"extraction_error": str(exc), "raw": text[:500]}


def process_single_invoice(file_name: str, file_bytes: bytes, batch_id: str) -> dict:
    """Run the 4-agent pipeline on a single uploaded invoice payload."""
    ensure_directories()
    clean_name = Path(file_name).name

    file_dir = BATCH_INVOICE_DIR / batch_id
    file_dir.mkdir(parents=True, exist_ok=True)
    save_path = file_dir / clean_name
    save_path.write_bytes(file_bytes)

    out_dir = BATCH_OUTPUT_DIR / batch_id
    out_dir.mkdir(parents=True, exist_ok=True)

    stem_key = safe_file_stem(clean_name)
    ocr_path = out_dir / f"{stem_key}_ocr.txt"
    extracted_path = out_dir / f"{stem_key}_extracted.json"
    validated_path = out_dir / f"{stem_key}_validated.json"
    decision_path = out_dir / f"{stem_key}_decision.json"

    ocr_text = extract_text(str(save_path), output_path=str(ocr_path))
    ocr_has_issue = is_ocr_error(ocr_text)

    raw_invoice = extract_invoice_data(ocr_text, output_path=str(extracted_path))
    extracted_invoice = parse_invoice_payload(raw_invoice)

    validation = validate_invoice(
        json_or_dict=extracted_invoice,
        output_path=str(validated_path),
    )

    decision = make_decision(
        json_or_dict=validation,
        output_path=str(decision_path),
    )

    return {
        "status": "success",
        "image_path": str(save_path),
        "ocr_text": ocr_text,
        "ocr_warning": ocr_text.strip() if ocr_has_issue else None,
        "invoice": extracted_invoice,
        "validation": validation,
        "decision": decision,
    }


def _extract_billed_to(invoice: dict) -> dict:
    billed_to = invoice.get("billed_to")
    if isinstance(billed_to, dict):
        return billed_to
    if billed_to:
        return {"name": str(billed_to)}
    return {}


def generate_csv_report(results: dict) -> str:
    rows = []
    for filename, res in results.items():
        if res.get("status") == "success":
            inv = res.get("invoice", {})
            val = res.get("validation", {})
            dec = res.get("decision", {})
            billed_to = _extract_billed_to(inv)
            field_issues = val.get("field_issues", [])
            m_count = sum(1 for i in field_issues if i.get("status") == "Blank")
            w_count = len(field_issues) - m_count

            rows.append({
                "File Name": filename,
                "Status": "Success",
                "Audit Verdict": "PASSED" if dec.get("decision") == "PASSED" else "NEEDS REVISION",
                "Invoice Number": inv.get("invoice_number") or "",
                "Vendor": inv.get("vendor_name") or "",
                "Customer": billed_to.get("name") or "",
                "Amount": inv.get("total") or "",
                "Invoice Date": inv.get("invoice_date") or "",
                "Due Date": inv.get("due_date") or "",
                "Missing Fields": m_count,
                "Data/Math Errors": w_count,
                "Summary": dec.get("summary") or dec.get("message") or "",
            })
        else:
            rows.append({
                "File Name": filename,
                "Status": "Failed",
                "Audit Verdict": "FAILED",
                "Invoice Number": "",
                "Vendor": "",
                "Customer": "",
                "Amount": "",
                "Invoice Date": "",
                "Due Date": "",
                "Missing Fields": 0,
                "Data/Math Errors": 0,
                "Summary": res.get("error", "Unknown error"),
            })
    return pd.DataFrame(rows).to_csv(index=False)


def generate_excel_report(results: dict) -> bytes:
    """Export full batch audit results as a formatted Excel workbook (.xlsx)."""
    rows = []
    for filename, res in results.items():
        if res.get("status") == "success":
            inv = res.get("invoice", {})
            val = res.get("validation", {})
            dec = res.get("decision", {})
            billed_to = _extract_billed_to(inv)
            field_issues = val.get("field_issues", [])
            m_count = sum(1 for i in field_issues if i.get("status") == "Blank")
            w_count = len(field_issues) - m_count

            rows.append({
                "File Name": filename,
                "Audit Verdict": "PASSED" if dec.get("decision") == "PASSED" else "NEEDS REVISION",
                "Invoice Number": inv.get("invoice_number") or "",
                "Vendor": inv.get("vendor_name") or "",
                "Customer": billed_to.get("name") or "",
                "Amount": inv.get("total") or "",
                "Invoice Date": inv.get("invoice_date") or "",
                "Due Date": inv.get("due_date") or "",
                "Validation Status": val.get("status") or "",
                "Missing Fields Count": m_count,
                "Data Errors Count": w_count,
                "Missing Fields Detail": "; ".join(
                    i.get("field", "") for i in field_issues if i.get("status") == "Blank"
                ),
                "Errors Detail": "; ".join(
                    i.get("issue", "") for i in field_issues if i.get("status") != "Blank"
                ),
                "Audit Summary": dec.get("summary") or dec.get("message") or "",
            })
        else:
            rows.append({
                "File Name": filename,
                "Audit Verdict": "FAILED",
                "Invoice Number": "",
                "Vendor": "",
                "Customer": "",
                "Amount": "",
                "Invoice Date": "",
                "Due Date": "",
                "Validation Status": "",
                "Missing Fields Count": 0,
                "Data Errors Count": 0,
                "Missing Fields Detail": "",
                "Errors Detail": "",
                "Audit Summary": res.get("error", "Unknown error"),
            })

    df = pd.DataFrame(rows)
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Invoice Audit Report")
        ws = writer.sheets["Invoice Audit Report"]
        for col in ws.columns:
            max_len = max((len(str(cell.value)) if cell.value is not None else 0) for cell in col)
            ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 4, 14), 60)
    return output.getvalue()


def create_zip_archive(results: dict) -> bytes:
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "a", zipfile.ZIP_DEFLATED, False) as zip_file:
        for filename, res in results.items():
            if res.get("status") == "success":
                stem_key = safe_file_stem(filename)
                if "invoice" in res:
                    zip_file.writestr(
                        f"{stem_key}_extracted.json",
                        json.dumps(res["invoice"], indent=4),
                    )
                if "validation" in res:
                    zip_file.writestr(
                        f"{stem_key}_validated.json",
                        json.dumps(res["validation"], indent=4),
                    )
                if "decision" in res:
                    zip_file.writestr(
                        f"{stem_key}_decision.json",
                        json.dumps(res["decision"], indent=4),
                    )
    return zip_buffer.getvalue()


def render_sidebar() -> None:
    st.sidebar.markdown("## Invoice Field Auditor")
    st.sidebar.markdown("Automated validation of invoice fields with missing/invalid detection and clear fix guidance.")
    st.sidebar.markdown("---")
    st.sidebar.markdown("### Workflow Pipeline")
    steps = [
        ("01 OCR & Parsing", "Extract text from images, PDFs, Excel, or CSV"),
        ("02 Data Extraction", "Structure raw text into standard invoice schema"),
        ("03 Field Validation", "Detect blank fields, invalid dates, and math errors"),
        ("04 Audit & Suggestions", "Provide clear verdict and step-by-step fixes"),
    ]
    for title, description in steps:
        st.sidebar.markdown(
            f"""
            <div class="pipeline-step">
                <strong>{escape(title)}</strong>
                <span>{escape(description)}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    st.sidebar.markdown("---")
    st.sidebar.markdown("### Technology Stack")
    st.sidebar.markdown("- Python 3.11\n- Streamlit\n- LangGraph\n- OpenRouter AI\n- Tesseract OCR / PyPDF\n- OpenPyXL / Pandas")


def render_header() -> None:
    st.markdown(
        """
        <div class="app-header">
            <div class="eyebrow">Multi-Agent Invoice Processing & Audit</div>
            <h1 class="app-title">AI Invoice Validation Dashboard</h1>
            <p class="app-subtitle">
                Upload invoice documents to automatically extract key fields, check financial math,
                spot missing or wrong data, and get clear, actionable fix suggestions.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_decision_banner(validation: dict, decision: dict) -> None:
    field_issues = validation.get("field_issues", [])
    missing_issues = [i for i in field_issues if i.get("status") == "Blank"]
    wrong_issues = [i for i in field_issues if i.get("status") != "Blank"]

    is_valid = validation.get("status") == "Valid" and len(field_issues) == 0

    if is_valid:
        css_class = "status-good"
        title = "✅ Passed — Invoice Verified & Ready for Approval"
        copy = decision.get("summary") or "All mandatory fields are present and financial calculations are accurate."
    elif missing_issues and wrong_issues:
        css_class = "status-bad"
        title = f"🚨 Action Needed: {len(missing_issues)} Missing Field(s) & {len(wrong_issues)} Data/Math Error(s)"
        copy = decision.get("summary") or "This invoice has missing required fields and invalid values. Follow the fix suggestions below."
    elif missing_issues:
        css_class = "status-bad"
        title = f"⚠️ Needs Revision: {len(missing_issues)} Required Field(s) Missing"
        copy = decision.get("summary") or "One or more required fields are blank or unreadable. Follow the suggestions below to complete."
    else:
        css_class = "status-warn"
        title = f"⚠️ Needs Revision: {len(wrong_issues)} Data or Calculation Error(s)"
        copy = decision.get("summary") or "Fields contain invalid formats or financial calculation mismatches."

    st.markdown(
        f"""
        <div class="status-banner {css_class}">
            <div class="status-title">{escape(title)}</div>
            <p class="status-copy">{escape(copy)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_badges(validation: dict, decision: dict) -> None:
    field_issues = validation.get("field_issues", [])
    missing_count = sum(1 for i in field_issues if i.get("status") == "Blank")
    wrong_count = len(field_issues) - missing_count

    val_status = validation.get("status", "Invalid")
    val_class = "badge-good" if val_status == "Valid" else "badge-bad"
    dec_class = "badge-good" if decision.get("decision") == "PASSED" else "badge-bad"

    missing_badge = (
        f'<span class="badge badge-bad">🔴 Missing: {missing_count}</span>'
        if missing_count > 0
        else '<span class="badge badge-good">✅ Missing: 0</span>'
    )
    wrong_badge = (
        f'<span class="badge" style="background:#ffedd5; color:#c2410c; border-color:#fdba74;">🟠 Data Errors: {wrong_count}</span>'
        if wrong_count > 0
        else '<span class="badge badge-good">✅ Errors: 0</span>'
    )

    items_list = validation.get("invoice", {}).get("items", [])
    line_item_count = len(items_list) if isinstance(items_list, list) else 0

    st.markdown(
        f"""
        <div class="badge-row">
            <span class="badge {val_class}">Validation: {escape(display_value(val_status))}</span>
            <span class="badge {dec_class}">Audit Verdict: {escape(display_value(decision.get("decision")))}</span>
            {missing_badge}
            {wrong_badge}
            <span class="badge badge-neutral">Line Items: {line_item_count}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_issue_cards(issues: List[dict], is_missing: bool) -> None:
    for issue in issues:
        field = issue.get("field", "Field")
        problem = issue.get("issue", "Field needs attention")
        suggestion = issue.get("suggestion", "Please verify this value.")
        if is_missing:
            bg, border, text_color, box_color, prefix, hint_label = (
                "rgba(244,63,94,0.12)",
                "#f43f5e",
                "#f43f5e",
                "#fda4af",
                "❌ Missing Field",
                "How to Fix",
            )
        else:
            bg, border, text_color, box_color, prefix, hint_label = (
                "rgba(245,158,11,0.12)",
                "#f59e0b",
                "#f59e0b",
                "#fde68a",
                "⚠️ Data / Math Error",
                "Correction Suggestion",
            )

        st.markdown(
            f"""
            <div style="background:{bg}; border:1.5px solid {border}; border-left:6px solid {border}; border-radius:12px; padding:16px; margin-bottom:14px;">
                <div style="font-size:1.05rem; font-weight:800; color:#ffffff; margin-bottom:6px;">
                    {prefix}: <span style="color:{text_color}; font-family:monospace; background:rgba(0,0,0,0.4); padding:2px 8px; border-radius:6px;">{escape(field)}</span>
                </div>
                <div style="color:#f1f5f9; font-size:0.95rem; margin-bottom:10px; font-weight:600;">
                    <strong>Detail:</strong> {escape(problem)}
                </div>
                <div style="background:rgba(15,23,42,0.8); border:1px solid {border}44; border-radius:8px; padding:10px 14px; color:{box_color}; font-size:0.9rem;">
                    💡 <strong>{hint_label}:</strong> {escape(suggestion)}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_summary_for_file(filename: str, result: dict) -> None:
    invoice = result.get("invoice", {})
    validation = result.get("validation", {})
    decision = result.get("decision", {})
    billed_to = _extract_billed_to(invoice)

    if result.get("ocr_warning"):
        st.warning(f"⚠️ **Document Reading Notice:** {result['ocr_warning']}")

    if invoice.get("extraction_error"):
        st.error(f"❌ **Extraction Parsing Issue:** {invoice['extraction_error']}")

    field_issues = validation.get("field_issues", [])
    missing_issues = [i for i in field_issues if i.get("status") == "Blank"]
    wrong_issues = [i for i in field_issues if i.get("status") != "Blank"]

    render_decision_banner(validation, decision)
    render_badges(validation, decision)

    st.markdown("### 🔍 Invoice Errors & Missing Fields Audit")

    if not field_issues:
        st.success("✅ **All Good!** No missing fields or calculation errors were found on this invoice.")
    else:
        col_incomplete, col_wrong = st.columns(2)
        with col_incomplete:
            st.markdown(f"#### 🔴 Missing / Blank Fields (`{len(missing_issues)}`)")
            if not missing_issues:
                st.success("✔ No missing fields detected.")
            else:
                render_issue_cards(missing_issues, is_missing=True)

        with col_wrong:
            st.markdown(f"#### 🟠 Data & Math Errors (`{len(wrong_issues)}`)")
            if not wrong_issues:
                st.success("✔ No data or math errors detected.")
            else:
                render_issue_cards(wrong_issues, is_missing=False)

    st.markdown("---")
    st.markdown("### 📊 Extracted Invoice Fields Summary")

    def _field_card(label: str, value: Any, field_key: str) -> str:
        val_str = display_value(value)
        is_flagged_missing = any(i.get("field") == field_key and i.get("status") == "Blank" for i in field_issues)
        is_wrong = any(i.get("field") == field_key and i.get("status") != "Blank" for i in field_issues)
        is_blank_val = val_str == "-" or val_str.lower() in {"none", "null", "n/a"}

        if is_flagged_missing or (is_blank_val and field_key not in OPTIONAL_FIELDS):
            border = "1.5px solid rgba(244, 63, 94, 0.5)"
            bg = "rgba(244, 63, 94, 0.08)"
            glow = "0 4px 18px rgba(244, 63, 94, 0.15)"
            tag = '<span style="color:#f43f5e; font-size:0.7rem; font-weight:800; background:rgba(244,63,94,0.18); border:1px solid rgba(244,63,94,0.3); padding:2px 8px; border-radius:999px;">🔴 MISSING</span>'
        elif is_wrong:
            border = "1.5px solid rgba(245, 158, 11, 0.5)"
            bg = "rgba(245, 158, 11, 0.08)"
            glow = "0 4px 18px rgba(245, 158, 11, 0.15)"
            tag = '<span style="color:#fbbf24; font-size:0.7rem; font-weight:800; background:rgba(245,158,11,0.18); border:1px solid rgba(245,158,11,0.3); padding:2px 8px; border-radius:999px;">🟠 INVALID</span>'
        elif is_blank_val and field_key in OPTIONAL_FIELDS:
            border = "1px solid rgba(148, 163, 184, 0.2)"
            bg = "rgba(30, 41, 59, 0.3)"
            glow = "none"
            tag = '<span style="color:#94a3b8; font-size:0.7rem; font-weight:800; background:rgba(148,163,184,0.12); border:1px solid rgba(148,163,184,0.25); padding:2px 8px; border-radius:999px;">OPTIONAL</span>'
        else:
            border = "1px solid rgba(255, 255, 255, 0.1)"
            bg = "rgba(30, 41, 59, 0.5)"
            glow = "none"
            tag = '<span style="color:#34d399; font-size:0.7rem; font-weight:800; background:rgba(16,185,129,0.15); border:1px solid rgba(16,185,129,0.3); padding:2px 8px; border-radius:999px;">🟢 VALID</span>'

        return f"""
        <div style="background:{bg}; border:{border}; box-shadow:{glow}; border-radius:12px; padding:14px; margin-bottom:12px; backdrop-filter:blur(10px);">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
                <span style="font-size:0.75rem; font-weight:700; color:#94a3b8; letter-spacing:0.05em;">{escape(label)}</span>
                {tag}
            </div>
            <div style="font-size:1.1rem; font-weight:800; color:#f8fafc; overflow-wrap:anywhere;">{escape(val_str)}</div>
        </div>
        """

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(_field_card("INVOICE NUMBER", invoice.get("invoice_number"), "invoice_number"), unsafe_allow_html=True)
    with c2:
        st.markdown(_field_card("CUSTOMER NAME", billed_to.get("name"), "billed_to.name"), unsafe_allow_html=True)
    with c3:
        st.markdown(_field_card("TOTAL AMOUNT", invoice.get("total"), "total"), unsafe_allow_html=True)
    with c4:
        st.markdown(_field_card("DUE DATE", invoice.get("due_date"), "due_date"), unsafe_allow_html=True)

    c5, c6, c7, c8, c9 = st.columns(5)
    vendor_val = invoice.get("vendor_name") or invoice.get("vendor")
    if isinstance(vendor_val, dict):
        vendor_val = vendor_val.get("name")
    with c5:
        st.markdown(_field_card("VENDOR NAME", vendor_val, "vendor_name"), unsafe_allow_html=True)
    with c6:
        st.markdown(_field_card("CUSTOMER ADDRESS", billed_to.get("address"), "billed_to.address"), unsafe_allow_html=True)
    with c7:
        st.markdown(_field_card("INVOICE DATE", invoice.get("invoice_date"), "invoice_date"), unsafe_allow_html=True)
    with c8:
        st.markdown(_field_card("SUBTOTAL", invoice.get("subtotal"), "subtotal"), unsafe_allow_html=True)
    with c9:
        st.markdown(_field_card("TAX", invoice.get("tax"), "tax"), unsafe_allow_html=True)

    image_path = result.get("image_path")
    if image_path and Path(image_path).suffix.lower() in IMAGE_EXTENSIONS and Path(image_path).exists():
        with st.expander("🖼️ View Uploaded Invoice Image", expanded=False):
            st.image(image_path, caption=filename, use_container_width=True)


def render_items(invoice: dict) -> None:
    items = invoice.get("items")
    if not isinstance(items, list) or not items:
        st.warning("No line items were extracted from this invoice.")
        return

    dict_items = [item for item in items if isinstance(item, dict)]
    if not dict_items:
        st.warning("Extracted line items could not be formatted as a table.")
        return

    frame = pd.DataFrame(dict_items)
    st.dataframe(frame, use_container_width=True, hide_index=True)


def render_raw_outputs(result: dict, filename: str = "invoice") -> None:
    invoice = result.get("invoice", {})
    validation = result.get("validation", {})
    decision = result.get("decision", {})
    stem_key = safe_file_stem(filename)

    download_cols = st.columns(3)
    with download_cols[0]:
        st.download_button(
            "Download invoice JSON",
            data=json.dumps(invoice, indent=4),
            file_name=f"{stem_key}_invoice.json",
            mime="application/json",
            use_container_width=True,
        )
    with download_cols[1]:
        st.download_button(
            "Download validation JSON",
            data=json.dumps(validation, indent=4),
            file_name=f"{stem_key}_validated.json",
            mime="application/json",
            use_container_width=True,
        )
    with download_cols[2]:
        st.download_button(
            "Download decision JSON",
            data=json.dumps(decision, indent=4),
            file_name=f"{stem_key}_decision.json",
            mime="application/json",
            use_container_width=True,
        )

    with st.expander("OCR / Extracted text", expanded=False):
        st.text(result.get("ocr_text", ""))

    with st.expander("Extracted invoice JSON", expanded=False):
        st.json(invoice)

    with st.expander("Validation result", expanded=False):
        st.json(validation)

    with st.expander("Decision result", expanded=False):
        st.json(decision)


def render_excel_preview(result: dict) -> None:
    """Show raw Excel/CSV data as a styled dataframe preview inside the inspector."""
    ocr_text = result.get("ocr_text", "")
    if not ocr_text or is_ocr_error(ocr_text):
        st.warning("No Excel/CSV data available to preview.")
        return

    st.markdown("#### 📊 Raw Excel / CSV Data Preview")
    st.markdown("The table below shows the raw content parsed directly from your Excel or CSV file:")

    try:
        lines = ocr_text.strip().split("\n")
        rows = []
        for line in lines:
            if line.startswith("=== Sheet:"):
                continue
            if "\t" in line:
                rows.append(line.split("\t"))
            elif ": " in line:
                key, _, val = line.partition(": ")
                rows.append([key.strip(), val.strip()])

        if rows:
            max_cols = max(len(r) for r in rows)
            rows = [r + [""] * (max_cols - len(r)) for r in rows]
            raw_header = rows[0]
            cleaned_header = []
            seen: Dict[str, int] = {}
            for idx, col in enumerate(raw_header):
                name = col.strip() or f"Column_{idx+1}"
                count = seen.get(name, 0)
                seen[name] = count + 1
                cleaned_header.append(f"{name}_{count}" if count > 0 else name)

            data_rows = rows[1:] if len(rows) > 1 else rows
            df = pd.DataFrame(data_rows, columns=cleaned_header)
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.text_area("Raw Content", ocr_text, height=300)
    except Exception as exc:
        st.text_area(f"Raw Content (preview note: {exc})", ocr_text, height=300)

    with st.expander("View Raw Extracted Text", expanded=False):
        st.code(ocr_text, language="text")


def render_results(results: dict) -> None:
    st.markdown("## Batch Summary Audit")

    table_rows = []
    total_files = len(results)
    total_passed = 0
    failed_files = []

    for filename, res in results.items():
        if res.get("status") == "success":
            inv = res.get("invoice", {})
            val = res.get("validation", {})
            dec = res.get("decision", {})
            billed_to = _extract_billed_to(inv)

            field_issues = val.get("field_issues", [])
            m_count = sum(1 for i in field_issues if i.get("status") == "Blank")
            w_count = len(field_issues) - m_count

            is_passed = dec.get("decision") == "PASSED"
            if is_passed:
                total_passed += 1

            m_str = f"🔴 {m_count} Missing" if m_count > 0 else "✅ None"
            w_str = f"🟠 {w_count} Error" if w_count > 0 else "✅ None"

            table_rows.append({
                "File Name": filename,
                "Audit Verdict": "✅ PASSED" if is_passed else "❌ FAILED (Needs Revision)",
                "Missing Fields": m_str,
                "Data/Math Errors": w_str,
                "Invoice Number": display_value(inv.get("invoice_number")),
                "Customer": display_value(billed_to.get("name")),
                "Amount": display_value(inv.get("total")),
                "Due Date": display_value(inv.get("due_date")),
            })
        else:
            err_text = str(res.get("error", "Error"))
            failed_files.append((filename, err_text))
            short_err = err_text[:55] + "..." if len(err_text) > 55 else err_text
            table_rows.append({
                "File Name": filename,
                "Audit Verdict": f"❌ FAILED: {short_err}",
                "Missing Fields": "-",
                "Data/Math Errors": "-",
                "Invoice Number": "-",
                "Customer": "-",
                "Amount": "-",
                "Due Date": "-",
            })

    total_failed = total_files - total_passed

    m1, m2, m3 = st.columns(3)
    with m1:
        st.metric("Total Uploaded", total_files)
    with m2:
        st.metric("Passed", total_passed)
    with m3:
        st.metric("Failed", total_failed)

    if failed_files:
        with st.expander(f"⚠️ {len(failed_files)} File(s) Encountered Processing Errors", expanded=True):
            for fname, err in failed_files:
                st.error(f"**{fname}**: {err}")

    st.markdown("### Batch Audit Overview")
    summary_df = pd.DataFrame(table_rows)
    st.dataframe(summary_df, use_container_width=True, hide_index=True)

    st.markdown("### Export Batch Outputs")
    dl_cols = st.columns(3)
    with dl_cols[0]:
        st.download_button(
            "📄 Download CSV Report",
            data=generate_csv_report(results),
            file_name="batch_invoices_report.csv",
            mime="text/csv",
            use_container_width=True,
        )
    with dl_cols[1]:
        st.download_button(
            "📊 Download Excel Report (.xlsx)",
            data=generate_excel_report(results),
            file_name="batch_invoices_report.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
    with dl_cols[2]:
        st.download_button(
            "🗜️ Download all JSONs (ZIP)",
            data=create_zip_archive(results),
            file_name="batch_extracted_jsons.zip",
            mime="application/zip",
            use_container_width=True,
        )

    st.divider()
    st.markdown("### Invoice Inspector")

    success_filenames = [fname for fname, res in results.items() if res.get("status") == "success"]
    if not success_filenames:
        st.info("No successfully processed invoices available to inspect.")
        return

    selected_filename = st.selectbox(
        "Select an invoice file to view detailed multi-agent audit & fix suggestions",
        success_filenames,
    )

    if selected_filename:
        st.markdown(f"#### Reviewing details for: `{selected_filename}`")
        res = results[selected_filename]
        invoice = res.get("invoice", {})

        is_excel = Path(selected_filename).suffix.lower() in EXCEL_CSV_EXTENSIONS
        tab_labels = ["Overview & Validation", "Line items", "Raw outputs"]
        if is_excel:
            tab_labels = ["Overview & Validation", "📊 Excel/CSV Preview", "Line items", "Raw outputs"]

        tabs = st.tabs(tab_labels)
        with tabs[0]:
            render_summary_for_file(selected_filename, res)
        if is_excel:
            with tabs[1]:
                render_excel_preview(res)
            with tabs[2]:
                render_items(invoice)
            with tabs[3]:
                render_raw_outputs(res, selected_filename)
        else:
            with tabs[1]:
                render_items(invoice)
            with tabs[2]:
                render_raw_outputs(res, selected_filename)


def render_empty_state() -> None:
    st.markdown(
        """
        <div style="background: rgba(30, 41, 59, 0.4); border: 1px dashed rgba(99, 102, 241, 0.3); border-radius: 14px; padding: 2.5rem; text-align: center; color: #94a3b8;">
            <div style="font-size: 2.5rem; margin-bottom: 0.8rem;">📂</div>
            <div style="font-size: 1.15rem; font-weight: 700; color: #f8fafc; margin-bottom: 0.4rem;">No Invoices Processed Yet</div>
            <p style="margin: 0; font-size: 0.95rem; line-height: 1.6;">
                Upload invoice files (Images, PDFs, Excel, CSV) on the left panel and click <strong>Process batch</strong>.<br/>
                Your multi-agent pipeline will run OCR, extract structured fields, audit missing/invalid values, and provide clear correction guidance.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def main() -> None:
    st.set_page_config(
        page_title="AI Invoice Processing Dashboard",
        page_icon=":page_facing_up:",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    os.chdir(PROJECT_ROOT)
    inject_styles()
    render_sidebar()
    render_header()
    ensure_directories()

    if "batch_results" not in st.session_state:
        st.session_state.batch_results = None
    if "uploader_key" not in st.session_state:
        st.session_state.uploader_key = 0
    if "current_batch_id" not in st.session_state:
        st.session_state.current_batch_id = None

    left_col, right_col = st.columns([0.95, 1.35], gap="large")

    with left_col:
        st.markdown("### Upload Batch")
        st.markdown(
            '<div style="font-size:0.82rem;color:#94a3b8;font-weight:600;margin-bottom:6px;">📎 Supported: Images (PNG/JPG/TIFF/BMP/WEBP), PDF, <span style="color:#34d399;">Excel (XLSX/XLS)</span>, <span style="color:#38bdf8;">CSV</span></div>',
            unsafe_allow_html=True,
        )
        uploaded_files = st.file_uploader(
            "Invoice documents",
            type=["png", "jpg", "jpeg", "pdf", "tiff", "bmp", "webp", "xlsx", "xls", "xlsm", "csv"],
            accept_multiple_files=True,
            label_visibility="collapsed",
            key=f"invoice_uploader_{st.session_state.uploader_key}",
        )

        if uploaded_files:
            if len(uploaded_files) > 20:
                st.warning("⚠️ Maximum 20 invoices per batch allowed. Processing will be limited to the first 20 selected files.")
                uploaded_files = uploaded_files[:20]
            else:
                st.info(f"📁 {len(uploaded_files)} file(s) selected for batch processing (Max 20).")

        process_clicked = st.button(
            "Process batch",
            type="primary",
            use_container_width=True,
            disabled=not uploaded_files,
        )

        if process_clicked and uploaded_files:
            uploaded_files = uploaded_files[:20]
            st.session_state.batch_results = {}
            batch_id = time.strftime("%Y%m%d_%H%M%S")
            st.session_state.current_batch_id = batch_id

            progress_bar = st.progress(0.0)
            status_text = st.empty()
            log_area = st.empty()

            # Read file bytes on the main thread before spawning workers
            file_payloads = [(f.name, f.getvalue()) for f in uploaded_files]
            total_files = len(file_payloads)
            max_workers = min(4, total_files)

            results: Dict[str, dict] = {}
            completed_count = 0
            succeeded_count = 0
            failed_count = 0
            log_lines: List[str] = []

            status_text.markdown(f"🚀 **Parallel processing started — {max_workers} invoice(s) at a time**")

            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_to_name = {
                    executor.submit(process_single_invoice, name, payload, batch_id): name
                    for name, payload in file_payloads
                }

                for future in as_completed(future_to_name):
                    filename = future_to_name[future]
                    try:
                        res = future.result()
                        results[filename] = res
                        succeeded_count += 1
                        verdict = res.get("decision", {}).get("decision", "DONE")
                        log_lines.append(f"✅ `{filename}` — {verdict}")
                    except Exception as exc:
                        error_msg = f"{type(exc).__name__}: {exc}"
                        results[filename] = {"status": "failed", "error": error_msg}
                        failed_count += 1
                        log_lines.append(f"❌ `{filename}` — failed: {error_msg}")

                    completed_count += 1
                    progress_bar.progress(completed_count / total_files)
                    status_text.markdown(
                        f"⏳ **({completed_count}/{total_files}) completed...** processing remaining files"
                    )
                    log_area.markdown("\n".join(log_lines))

            st.session_state.batch_results = results
            log_area.empty()
            status_text.markdown("✅ **Batch processing completed!**")

            if failed_count == 0:
                st.success(f"All {total_files} invoice(s) processed successfully! Check the summary on the right.")
            elif succeeded_count > 0:
                st.warning(f"Processed {total_files} file(s): {succeeded_count} succeeded, {failed_count} failed.")
            else:
                st.error(f"All {total_files} file(s) failed to process. Check the error panel on the right.")

        if st.session_state.batch_results or uploaded_files:
            if st.button("Reset / Clear batch", use_container_width=True):
                active_batch_id = st.session_state.get("current_batch_id")
                if active_batch_id:
                    shutil.rmtree(BATCH_INVOICE_DIR / active_batch_id, ignore_errors=True)
                    shutil.rmtree(BATCH_OUTPUT_DIR / active_batch_id, ignore_errors=True)
                st.session_state.batch_results = None
                st.session_state.current_batch_id = None
                st.session_state.uploader_key += 1
                st.rerun()

    with right_col:
        if st.session_state.batch_results:
            render_results(st.session_state.batch_results)
        else:
            render_empty_state()

    st.divider()
    st.caption("Built with Python, Streamlit, LangGraph, OpenRouter, Tesseract OCR, and PyPDF.")


if __name__ == "__main__":
    main()
