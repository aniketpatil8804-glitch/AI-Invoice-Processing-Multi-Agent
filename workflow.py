import json
import sys
from typing import TypedDict

# Reconfigure stdout/stderr to UTF-8 to prevent Windows terminal encoding errors
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

from langgraph.graph import StateGraph, END

from agents.decision_agent import make_decision
from agents.extraction_agent import extract_invoice_data
from agents.ocr_agent import extract_text, is_ocr_error
from agents.validation_agent import validate_invoice


class InvoiceState(TypedDict, total=False):
    image_path: str
    invoice_text: str
    extracted_json: str
    validation_result: dict
    decision: dict


def ocr_node(state: InvoiceState) -> dict:
    print("\n===== 01 OCR & PARSING STARTED =====")
    image_path = state.get("image_path", "data/invoices/invoice.png")
    text = extract_text(image_path, output_path="data/output/ocr_output.txt")
    if is_ocr_error(text):
        print(f"⚠️ OCR Warning: {text.splitlines()[0]}")
    else:
        print(f"✔ Extracted {len(text)} characters from '{image_path}'")
    print("===== 01 OCR & PARSING COMPLETED =====\n")
    return {"invoice_text": text}


def extraction_node(state: InvoiceState) -> dict:
    print("===== 02 DATA EXTRACTION STARTED =====")
    out_path = "data/output/extracted_invoice.json"
    invoice_text = state.get("invoice_text", "")
    result = extract_invoice_data(invoice_text, output_path=out_path)
    print(result)
    print("===== 02 DATA EXTRACTION COMPLETED =====\n")
    return {"extracted_json": out_path}


def validation_node(state: InvoiceState) -> dict:
    print("===== 03 FIELD VALIDATION STARTED =====")
    extracted_input = state.get("extracted_json") or "data/output/extracted_invoice.json"
    result = validate_invoice(extracted_input, output_path="data/output/validated_invoice.json")
    print(f"Status: {result.get('status')} | {result.get('summary', '')}")
    print("===== 03 FIELD VALIDATION COMPLETED =====\n")
    return {"validation_result": result}


def decision_node(state: InvoiceState) -> dict:
    print("===== 04 AUDIT DECISION STARTED =====")
    val_input = state.get("validation_result") or "data/output/validated_invoice.json"
    result = make_decision(val_input, output_path="data/output/final_decision.json")
    print(f"Decision: {result.get('decision')} | {result.get('message', '')}")
    print("===== 04 AUDIT DECISION COMPLETED =====\n")
    return {"decision": result}


def build_graph():
    """Build and compile the multi-agent invoice processing graph."""
    graph = StateGraph(InvoiceState)

    graph.add_node("OCR", ocr_node)
    graph.add_node("Extraction", extraction_node)
    graph.add_node("Validation", validation_node)
    graph.add_node("Decision", decision_node)

    graph.set_entry_point("OCR")
    graph.add_edge("OCR", "Extraction")
    graph.add_edge("Extraction", "Validation")
    graph.add_edge("Validation", "Decision")
    graph.add_edge("Decision", END)

    return graph.compile()


def format_cli_report(state: dict) -> str:
    """Format a clean, human-readable summary of the pipeline outcome."""
    validation = state.get("validation_result", {})
    decision = state.get("decision", {})
    invoice = validation.get("invoice", {})
    billed_to = invoice.get("billed_to") if isinstance(invoice.get("billed_to"), dict) else {}
    issues = validation.get("field_issues", [])

    lines = [
        "=" * 64,
        "INVOICE AUDIT SUMMARY REPORT",
        "=" * 64,
        f"Source File    : {state.get('image_path', '-')}",
        f"Invoice Number : {invoice.get('invoice_number') or '-'}",
        f"Vendor Name    : {invoice.get('vendor_name') or '-'}",
        f"Customer Name  : {billed_to.get('name') or '-'}",
        f"Invoice Date   : {invoice.get('invoice_date') or '-'}",
        f"Due Date       : {invoice.get('due_date') or '-'}",
        f"Total Amount   : {invoice.get('total') or '-'}",
        f"Line Items     : {len(invoice.get('items') or [])}",
        "-" * 64,
        f"Validation     : {validation.get('status', 'Unknown')}",
        f"Audit Decision : {decision.get('decision', 'Unknown')}",
        f"Summary        : {decision.get('summary') or decision.get('message', '')}",
    ]

    if issues:
        lines.append("-" * 64)
        lines.append(f"Issues Detected ({len(issues)}):")
        for idx, issue in enumerate(issues, 1):
            lines.append(
                f"  {idx}. [{issue.get('status', 'Issue')}] {issue.get('field', 'field')}: "
                f"{issue.get('issue', '')}\n"
                f"     -> Fix: {issue.get('suggestion', '')}"
            )
    else:
        lines.append("Issues Detected: None (All fields complete & verified)")

    lines.append("=" * 64)
    lines.append("Saved outputs in: data/output/ (ocr_output.txt, extracted_invoice.json, validated_invoice.json, final_decision.json)")
    return "\n".join(lines)


# Compile once at module level — subsequent imports reuse the compiled graph
app = build_graph()


if __name__ == "__main__":
    target_path = sys.argv[1] if len(sys.argv) > 1 else "data/invoices/invoice.png"
    final_state = app.invoke({"image_path": target_path})
    print(format_cli_report(final_state))
