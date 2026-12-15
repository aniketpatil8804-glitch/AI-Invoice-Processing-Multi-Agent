from datetime import datetime
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.append(str(PROJECT_ROOT))


def _is_blank(val: Any) -> bool:
    """Return True if value is None, empty, or a known blank placeholder."""
    if val is None:
        return True
    val_str = str(val).strip()
    return val_str == "" or val_str.lower() in {"null", "none", "n/a", "unknown", "nan", "-"}


def _to_float(val: Any) -> Optional[float]:
    """
    Parse numeric currency strings across US ($1,500.50), Indian (₹3,25,000.00),
    and European (67.732,60 € / 464,18 €) number formats.
    """
    if _is_blank(val):
        return None
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)

    raw = re.sub(r"[^\d.,-]", "", str(val)).strip()
    if not raw or raw in {"-", ".", ",", "-.", "-,"}:
        return None

    # Handle European decimal format when comma appears after the last dot (e.g. 67.732,60)
    # or when comma is the only decimal separator with 1-2 trailing digits (e.g. 464,18)
    if "," in raw and "." in raw:
        if raw.rfind(",") > raw.rfind("."):
            normalized = raw.replace(".", "").replace(",", ".")
        else:
            normalized = raw.replace(",", "")
    elif "," in raw:
        if re.search(r",\d{1,2}$", raw) and raw.count(",") == 1:
            normalized = raw.replace(",", ".")
        else:
            normalized = raw.replace(",", "")
    else:
        normalized = raw

    try:
        return float(normalized)
    except (ValueError, TypeError):
        return None


def _parse_date(date_val: Any) -> Optional[datetime]:
    """Attempt to parse a date string using standard invoice date formats."""
    if _is_blank(date_val):
        return None
    s = str(date_val).strip()
    formats = (
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%m/%d/%Y",
        "%d-%m-%Y",
        "%m-%d-%Y",
        "%d.%m.%Y",
        "%d %b %Y",
        "%d %B %Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%Y/%m/%d",
    )
    for fmt in formats:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def validate_invoice(
    json_or_dict: Union[str, Dict[str, Any]] = "data/output/extracted_invoice.json",
    output_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Validate an extracted invoice dict or JSON file.
    Detects missing/blank fields, invalid formats/dates, and calculation mismatches,
    returning clear errors and actionable field-by-field fix suggestions.
    """
    if isinstance(json_or_dict, dict):
        invoice = json_or_dict
    else:
        json_path = str(json_or_dict)
        if not os.path.exists(json_path):
            return {
                "status": "Invalid",
                "summary": "Extracted invoice file was not found.",
                "errors": [f"File not found: {json_path}"],
                "field_issues": [
                    {
                        "field": "file",
                        "status": "Missing",
                        "issue": f"Invoice JSON file does not exist at {json_path}",
                        "suggestion": "Run OCR and Extraction step before running validation.",
                    }
                ],
                "invoice": {},
            }

        try:
            with open(json_path, "r", encoding="utf-8") as file:
                invoice = json.load(file)
        except Exception as exc:
            return {
                "status": "Invalid",
                "summary": "Extracted invoice JSON is unreadable or malformed.",
                "errors": [f"Corrupted or invalid JSON in {json_path}: {exc}"],
                "field_issues": [
                    {
                        "field": "json_structure",
                        "status": "Invalid",
                        "issue": f"Could not parse JSON: {exc}",
                        "suggestion": "Re-run data extraction or verify file contents.",
                    }
                ],
                "invoice": {},
            }

    if not isinstance(invoice, dict):
        invoice = {}

    errors: List[str] = []
    field_issues: List[Dict[str, str]] = []

    def add_issue(field: str, status: str, error_msg: str, issue_desc: str, suggestion: str) -> None:
        errors.append(error_msg)
        field_issues.append({
            "field": field,
            "status": status,
            "issue": issue_desc,
            "suggestion": suggestion,
        })

    # 1. Header Fields
    inv_num = invoice.get("invoice_number") or invoice.get("invoice_no") or invoice.get("number")
    if _is_blank(inv_num):
        add_issue(
            "invoice_number",
            "Blank",
            "Invoice Number Missing",
            "Invoice Number is blank or unreadable.",
            "Provide a unique Invoice Number (e.g. INV-2024-001).",
        )

    inv_date = invoice.get("invoice_date") or invoice.get("date")
    parsed_inv_date = None
    if _is_blank(inv_date):
        add_issue(
            "invoice_date",
            "Blank",
            "Invoice Date Missing",
            "Invoice Date is blank or missing.",
            "Fill in the Invoice Date (e.g. YYYY-MM-DD or MM/DD/YYYY).",
        )
    else:
        parsed_inv_date = _parse_date(inv_date)
        if parsed_inv_date is None:
            add_issue(
                "invoice_date",
                "Invalid",
                f"Invalid Invoice Date Format: {inv_date}",
                f"Invoice Date '{inv_date}' is not a valid calendar date.",
                "Use a standard date format such as YYYY-MM-DD (e.g. 2024-05-04).",
            )

    due_date = invoice.get("due_date") or invoice.get("payment_due_date")
    parsed_due_date = None
    if _is_blank(due_date):
        add_issue(
            "due_date",
            "Blank",
            "Due Date Missing",
            "Payment Due Date is blank or missing.",
            "Specify the payment Due Date to prevent payment delays.",
        )
    else:
        parsed_due_date = _parse_date(due_date)
        if parsed_due_date is None:
            add_issue(
                "due_date",
                "Invalid",
                f"Invalid Due Date Format: {due_date}",
                f"Due Date '{due_date}' is not a valid calendar date.",
                "Use a standard date format such as YYYY-MM-DD (e.g. 2024-05-18).",
            )

    # Chronological Date Sequence Check
    if parsed_inv_date and parsed_due_date and parsed_due_date < parsed_inv_date:
        inv_str = parsed_inv_date.strftime("%Y-%m-%d")
        due_str = parsed_due_date.strftime("%Y-%m-%d")
        date_err = f"Due Date ({due_str}) is earlier than Invoice Date ({inv_str})."
        add_issue(
            "due_date",
            "Invalid",
            date_err,
            date_err,
            f"Ensure Payment Due Date is on or after the Invoice Date ({inv_str}).",
        )

    # Vendor Info
    vendor_val = invoice.get("vendor_name") or invoice.get("vendor") or invoice.get("supplier") or invoice.get("seller")
    vendor_name = vendor_val.get("name") if isinstance(vendor_val, dict) else vendor_val
    if _is_blank(vendor_name):
        add_issue(
            "vendor_name",
            "Blank",
            "Vendor Name Missing",
            "Vendor / Supplier Name is blank or missing.",
            "Add the vendor's legal or trade name.",
        )

    # 2. Customer / Billed To Fields
    billed_to = invoice.get("billed_to") or invoice.get("customer") or invoice.get("client") or {}
    if isinstance(billed_to, dict):
        cust_name = billed_to.get("name")
    elif isinstance(billed_to, str):
        cust_name = billed_to
    else:
        cust_name = None

    if _is_blank(cust_name):
        add_issue(
            "billed_to.name",
            "Blank",
            "Customer Name Missing",
            "Customer/Billed-To Name is blank.",
            "Specify the recipient or client organization name.",
        )

    # 3. Financial Fields & Math Validation
    total_val = invoice.get("total") or invoice.get("grand_total") or invoice.get("total_amount")
    subtotal_val = invoice.get("subtotal") or invoice.get("sub_total")
    tax_val = invoice.get("tax") or invoice.get("tax_amount") or invoice.get("gst") or invoice.get("vat")

    total_num = _to_float(total_val)
    subtotal_num = _to_float(subtotal_val)
    tax_num = _to_float(tax_val)

    if _is_blank(total_val):
        add_issue(
            "total",
            "Blank",
            "Total Amount Missing",
            "Total invoice amount is blank or missing.",
            "Enter the final invoice total amount.",
        )
    elif total_num is None:
        add_issue(
            "total",
            "Invalid",
            "Invalid Total Amount Format",
            f"Total amount '{total_val}' is not a valid numeric value.",
            "Ensure Total Amount is numeric (e.g. 1500.50).",
        )
    elif total_num < 0:
        add_issue(
            "total",
            "Invalid",
            "Negative Total Amount",
            f"Total amount ({total_num}) cannot be negative on a standard invoice.",
            "Verify whether this document is a credit note or correct the negative sign.",
        )

    if not _is_blank(subtotal_val) and subtotal_num is None:
        add_issue(
            "subtotal",
            "Invalid",
            "Invalid Subtotal Format",
            f"Subtotal '{subtotal_val}' is not a valid numeric value.",
            "Ensure Subtotal is numeric (e.g. 1200.00).",
        )

    if not _is_blank(tax_val) and tax_num is None:
        add_issue(
            "tax",
            "Invalid",
            "Invalid Tax Format",
            f"Tax amount '{tax_val}' is not a valid numeric value.",
            "Ensure Tax is numeric (e.g. 150.00).",
        )

    # Subtotal + Tax == Total Check
    if subtotal_num is not None and tax_num is not None and total_num is not None:
        calculated_total = round(subtotal_num + tax_num, 2)
        if abs(calculated_total - total_num) > 0.05:
            msg = f"Financial Mismatch: Subtotal ({subtotal_num:,.2f}) + Tax ({tax_num:,.2f}) != Total ({total_num:,.2f})"
            add_issue(
                "total_calculation",
                "Invalid",
                msg,
                f"Subtotal ({subtotal_num:,.2f}) + Tax ({tax_num:,.2f}) = {calculated_total:,.2f}, which does not match Total ({total_num:,.2f}).",
                f"Adjust subtotal/tax or update total to match calculated value of {calculated_total:,.2f}.",
            )

    # 4. Line Items Validation
    items = invoice.get("items") or []
    if not isinstance(items, list) or len(items) == 0:
        add_issue(
            "items",
            "Blank",
            "Items Missing",
            "No itemized line items found on invoice.",
            "Include at least one item row with description, quantity, and unit price.",
        )
    else:
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                add_issue(
                    f"items[{idx}]",
                    "Invalid",
                    f"Item #{idx+1} Malformed",
                    f"Line Item #{idx+1} is not a structured object.",
                    "Ensure each line item has description, quantity, price, and total fields.",
                )
                continue

            desc = item.get("description") or item.get("name") or item.get("item")
            qty = item.get("quantity") if item.get("quantity") is not None else (item.get("qty") or item.get("count"))
            price = item.get("price") if item.get("price") is not None else (item.get("unit_price") or item.get("rate"))
            item_total = item.get("total") if item.get("total") is not None else (item.get("amount") or item.get("line_total"))

            if _is_blank(desc):
                add_issue(
                    f"items[{idx}].description",
                    "Blank",
                    f"Item #{idx+1} Description Missing",
                    f"Description for Line Item #{idx+1} is missing.",
                    f"Specify a clear item name/description for Line Item #{idx+1}.",
                )

            q_num = _to_float(qty)
            if _is_blank(qty):
                add_issue(
                    f"items[{idx}].quantity",
                    "Blank",
                    f"Item #{idx+1} Quantity Missing",
                    f"Quantity for Line Item #{idx+1} is missing.",
                    f"Provide quantity count (e.g. 1, 5, 10) for Line Item #{idx+1}.",
                )
            elif q_num is None or q_num <= 0:
                add_issue(
                    f"items[{idx}].quantity",
                    "Invalid",
                    f"Item #{idx+1} Invalid Quantity",
                    f"Quantity '{qty}' for Line Item #{idx+1} must be a positive number.",
                    f"Enter a valid quantity greater than 0 for Line Item #{idx+1}.",
                )

            p_num = _to_float(price)
            if _is_blank(price):
                add_issue(
                    f"items[{idx}].price",
                    "Blank",
                    f"Item #{idx+1} Price Missing",
                    f"Unit Price for Line Item #{idx+1} is missing.",
                    f"Provide unit price (e.g. 99.99) for Line Item #{idx+1}.",
                )
            elif p_num is None or p_num < 0:
                add_issue(
                    f"items[{idx}].price",
                    "Invalid",
                    f"Item #{idx+1} Invalid Price",
                    f"Unit Price '{price}' for Line Item #{idx+1} must be a non-negative number.",
                    f"Provide a valid numeric unit price for Line Item #{idx+1}.",
                )

            t_num = _to_float(item_total)
            if not _is_blank(item_total) and t_num is None:
                add_issue(
                    f"items[{idx}].total",
                    "Invalid",
                    f"Item #{idx+1} Invalid Line Total",
                    f"Line total '{item_total}' for Line Item #{idx+1} is not numeric.",
                    f"Enter a valid numeric total for Line Item #{idx+1}.",
                )
            elif q_num is not None and p_num is not None and t_num is not None:
                calc_item_total = round(q_num * p_num, 2)
                if abs(calc_item_total - t_num) > 0.05:
                    item_desc_label = str(desc) if not _is_blank(desc) else f"#{idx+1}"
                    item_math_err = (
                        f"Line Item '{item_desc_label}': {q_num:g} × {p_num:,.2f} = {calc_item_total:,.2f}, "
                        f"but line total is {t_num:,.2f}."
                    )
                    add_issue(
                        f"items[{idx}].total_calculation",
                        "Invalid",
                        item_math_err,
                        item_math_err,
                        f"Correct line item total to {calc_item_total:,.2f}.",
                    )

    is_valid = len(errors) == 0 and len(field_issues) == 0
    missing_cnt = sum(1 for i in field_issues if i.get("status") == "Blank")
    wrong_cnt = len(field_issues) - missing_cnt

    if is_valid:
        summary = "All required fields are complete and all financial calculations match."
    else:
        summary = (
            f"Found {len(field_issues)} issue(s): {missing_cnt} missing/blank field(s) "
            f"and {wrong_cnt} format or calculation error(s)."
        )

    result = {
        "status": "Valid" if is_valid else "Invalid",
        "summary": summary,
        "errors": errors,
        "field_issues": field_issues,
        "invoice": invoice,
    }

    write_path = output_path if output_path else "data/output/validated_invoice.json"
    parent_dir = os.path.dirname(write_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
    with open(write_path, "w", encoding="utf-8") as file:
        json.dump(result, file, indent=4)

    return result


if __name__ == "__main__":
    test_result = validate_invoice()
    print(json.dumps(test_result, indent=4))
