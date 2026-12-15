import json
import re
import sys
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.append(str(PROJECT_ROOT))

# Reconfigure stdout/stderr to UTF-8 to prevent Windows terminal encoding errors
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

from agents.ocr_agent import extract_text, is_ocr_error
from utils.gemini_client import client


def _empty_invoice_json() -> str:
    """Return a standardized blank invoice schema as JSON string."""
    empty_payload = {
        "invoice_number": None,
        "invoice_date": None,
        "due_date": None,
        "vendor_name": None,
        "subtotal": None,
        "tax": None,
        "total": None,
        "billed_to": {"name": None, "address": None, "account": None},
        "items": [],
    }
    return json.dumps(empty_payload, indent=4)


def run_fallback_parser(text: str) -> str:
    """
    Regex-based fallback parser to extract structured invoice fields offline
    or when external LLM APIs are unavailable or rate-limited.
    """
    if is_ocr_error(text):
        return _empty_invoice_json()

    # Detect primary currency symbol
    currency = "$"
    if "₹" in text or re.search(r"\b(?:INR|Rupees|Rs\.?|GSTIN)\b", text, re.IGNORECASE):
        currency = "₹"
    elif "€" in text or re.search(r"\bEUR\b", text):
        currency = "€"
    elif "£" in text or re.search(r"\bGBP\b", text):
        currency = "£"
    elif "¥" in text or re.search(r"\b(?:JPY|CNY)\b", text):
        currency = "¥"

    def clean_date(d_str: Optional[str]) -> Optional[str]:
        if not d_str:
            return None
        months = {
            "jan": "01", "feb": "02", "mar": "03", "apr": "04", "may": "05", "jun": "06",
            "jul": "07", "aug": "08", "sep": "09", "oct": "10", "nov": "11", "dec": "12",
        }
        d_clean = re.sub(r"[^\w\s/.,-]", "", str(d_str)).strip()

        # DD Month YYYY (e.g. 04 May 2024 or 18-May-2024)
        m = re.search(r"(\d{1,2})[-/\s]+([A-Za-z]{3,9})[-/\s,]+(\d{4})", d_clean)
        if m:
            day, mon, year = m.groups()
            mon_num = months.get(mon.lower()[:3], "01")
            return f"{year}-{mon_num}-{int(day):02d}"

        # Month DD, YYYY (e.g. May 04, 2024 or August 17, 2026)
        m = re.search(r"([A-Za-z]{3,9})[-/\s]+(\d{1,2})(?:st|nd|rd|th)?[-/\s,]+(\d{4})", d_clean)
        if m:
            mon, day, year = m.groups()
            mon_num = months.get(mon.lower()[:3], "01")
            return f"{year}-{mon_num}-{int(day):02d}"

        # YYYY-MM-DD
        m = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", d_clean)
        if m:
            y, mo, d = m.groups()
            return f"{y}-{int(mo):02d}-{int(d):02d}"

        # DD.MM.YYYY (dot-separated European date)
        m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", d_clean)
        if m:
            p1, p2, year = m.groups()
            return f"{year}-{int(p2):02d}-{int(p1):02d}"

        # DD/MM/YYYY or MM/DD/YYYY
        m = re.search(r"(\d{1,2})[-/]+(\d{1,2})[-/]+(\d{4})", d_clean)
        if m:
            p1, p2, year = m.groups()
            p1_n, p2_n = int(p1), int(p2)
            if p2_n > 12 and p1_n <= 12:
                return f"{year}-{p1_n:02d}-{p2_n:02d}"
            if p1_n > 12 and p2_n <= 12:
                return f"{year}-{p2_n:02d}-{p1_n:02d}"
            if currency == "$":
                return f"{year}-{p1_n:02d}-{p2_n:02d}"
            return f"{year}-{p2_n:02d}-{p1_n:02d}"

        return d_clean or None

    # 1. Invoice Number
    inv_num = None
    inv_patterns = [
        r"Invoice\s*(?:No\.?|Number|#)\s*[:\s]+([A-Za-z0-9_-]+)",
        r"\bINV-[A-Za-z0-9_-]+",
        r"\bInvoice\s*[:\s]+([A-Za-z0-9_-]*\d[A-Za-z0-9_-]*)",
        r"\bNO\.?\s*([0-9]{4,})",
        r"\bBill\s*No\.?\s*[:\s]+([A-Za-z0-9_-]+)",
    ]
    for pattern in inv_patterns:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            inv_num = m.group(1).strip() if m.groups() else m.group(0).strip()
            break

    # 2. Dates
    inv_date, due_date = None, None
    m_inv_d = (
        re.search(r"Invoice\s*Date\s*[:\s]+([^\n]+)", text, re.IGNORECASE)
        or re.search(r"\bDATE\s*[:\s]+([0-9A-Za-z/.,-]+)", text, re.IGNORECASE)
        or re.search(r"\bDated\s*[:\s]+([^\n]+)", text, re.IGNORECASE)
    )
    if m_inv_d:
        inv_date = clean_date(m_inv_d.group(1).strip())

    m_due_d = (
        re.search(r"Due\s*Date\s*[:\s]+([^\n]+)", text, re.IGNORECASE)
        or re.search(r"Payment\s*Due\s*(?:Date)?\s*[:\s]+([^\n]+)", text, re.IGNORECASE)
        or re.search(r"Payment\s*details\s*:\s*(\d{1,2}[./-]\d{1,2}[./-]\d{4})", text, re.IGNORECASE)
    )
    if m_due_d:
        due_date = clean_date(m_due_d.group(1).strip())

    # 3. Vendor Name
    vendor_name = None
    m_v = re.search(
        r"(?:Account\s*Name|For)\s*[:\s]+([A-Za-z0-9\s.,&-]+?(?:Pvt\.?\s*Ltd\.?|Ltd\.?|Inc\.?|LLC|Corp\.?|Services?|Solutions?|Technologies))",
        text,
        re.IGNORECASE,
    )
    if m_v:
        vendor_name = m_v.group(1).strip()

    if not vendor_name:
        m_from = re.search(r"(?:From|Vendor|Supplier|Company|Provider)\s*[:\s]+([^\n]+)", text, re.IGNORECASE)
        if m_from:
            candidate = m_from.group(1).strip()
            if len(candidate) > 2 and not any(k in candidate.lower() for k in ["invoice", "date", "bill"]):
                vendor_name = candidate

    if not vendor_name:
        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
        for ln in lines:
            if any(term in ln.lower() for term in ["invoice", "billed to", "date", "total", "payment", "description", "terms", "condition", "thank you", "within"]):
                continue
            if any(kw in ln.lower() for kw in ["pvt", "ltd", "inc", "corp", "llc", "service", "solution", "tech", "enterprises", "company"]):
                if not re.search(r"^\d+\s+[A-Za-z]+", ln):
                    vendor_name = ln
                    break

    # 4. Customer / Billed To
    billed_to_name = None
    billed_to_address = None
    account_num = None

    m_acc = re.search(r"(?:Account|A/C|Alc\s*Number)\s*(?:Number|No\.?)?\s*[:—_\s]+([A-Za-z0-9]+)", text, re.IGNORECASE)
    if m_acc:
        account_num = m_acc.group(1).strip()

    m_bill = re.search(r"\b(?:BILLED?\s*TO|INVOICE\s*TO|BILL\s*TO)\b[:\s]*([^\n]*)", text, re.IGNORECASE)
    if m_bill:
        inline_text = re.sub(r"(?:SHIP\s*TO|PAYMENT\s*DETAILS|Account.*).*", "", m_bill.group(1), flags=re.IGNORECASE).strip()
        after_header = text[m_bill.end():]
        lines = [ln.strip() for ln in after_header.split("\n") if ln.strip()]

        if inline_text and len(inline_text) > 1:
            billed_to_name = inline_text
            addr_source = lines[:3]
        elif lines:
            first_line = re.sub(r"(?:Account|Acc|A/C)\s*[:\s].*", "", lines[0], flags=re.IGNORECASE).strip()
            half = len(first_line) // 2
            if half > 4 and first_line[:half].strip() == first_line[half:].strip():
                first_line = first_line[:half].strip()
            billed_to_name = first_line or None
            addr_source = lines[1:4]
        else:
            addr_source = []

        addr_parts = []
        for al in addr_source:
            if any(t in al.lower() for t in ["gstin", "state code", "description", "po number", "item", "payment", "bank", "due date"]):
                break
            half_a = len(al) // 2
            if half_a > 4 and al[:half_a].strip() == al[half_a:].strip():
                al = al[:half_a].strip()
            addr_parts.append(al)
        if addr_parts:
            billed_to_address = ", ".join(addr_parts)
    else:
        m_cust = re.search(r"Customer\s*(?:Name)?\s*[:\s]+([^\n]+)", text, re.IGNORECASE)
        if m_cust:
            billed_to_name = m_cust.group(1).strip()

    # 5. Financial Totals
    subtotal = None
    tax = None
    total = None

    m_sub = (
        re.search(r"Sub\s*Total\s*[:\s]*[$₹€£¥]?\s*([\d,.]+)", text, re.IGNORECASE)
        or re.search(r"PRICE\s*NET\s*[:\s]*[$₹€£¥]?\s*([\d,.]+)", text, re.IGNORECASE)
    )
    if m_sub:
        subtotal = f"{currency}{m_sub.group(1).strip()}"

    taxes = re.findall(
        r"(?:CGST|SGST|IGST|VAT|Tax)\s*(?:(?:@\s*)?\d+(?:\.\d+)?%\s*)?[:\s]+[$₹€£¥]?\s*([\d,.]+)(?!\s*%)",
        text,
        re.IGNORECASE,
    )
    if not taxes:
        taxes = re.findall(
            r"(?:PLUS\s*\d+%?\s*)?(?:CGST|SGST|IGST|VAT|Tax)\s+[$₹€£¥]?\s*([\d,.]+)\s*[$₹€£¥]?(?!\s*%)",
            text,
            re.IGNORECASE,
        )
    if taxes:
        valid_tax_vals = []
        for t in taxes:
            try:
                num_str = t.strip()
                # Convert European 8.318,04 -> 8318.04 if applicable
                if "," in num_str and "." in num_str and num_str.rfind(",") > num_str.rfind("."):
                    num_str = num_str.replace(".", "").replace(",", ".")
                elif "," in num_str and re.search(r",\d{1,2}$", num_str):
                    num_str = num_str.replace(",", ".")
                else:
                    num_str = num_str.replace(",", "")
                valid_tax_vals.append(float(num_str))
            except ValueError:
                pass
        if valid_tax_vals:
            tax = f"{currency}{sum(valid_tax_vals):,.2f}"

    m_tot = (
        re.search(r"Total\s*Amount\s*(?:\([A-Za-z]+\))?\s*[:\s]*[$₹€£¥]?\s*([\d,.]+)", text, re.IGNORECASE)
        or re.search(r"Grand\s*Total\s*[:\s]*[$₹€£¥]?\s*([\d,.]+)", text, re.IGNORECASE)
        or re.search(r"INVOICE\s*TOTAL\s*[:\s]*[$₹€£¥]?\s*([\d,.]+)", text, re.IGNORECASE)
    )
    if not m_tot:
        for ln in text.split("\n"):
            if "sub" not in ln.lower() and re.search(r"\bTotal\b", ln, re.IGNORECASE):
                m_t = re.search(r"Total\s*[:\s]*[$₹€£¥]?\s*([\d,.]+)", ln, re.IGNORECASE)
                if m_t:
                    m_tot = m_t
                    break
    if m_tot:
        total = f"{currency}{m_tot.group(1).strip()}"

    # 6. Line Items Extraction
    items = []
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    skip_words = (
        "subtotal", "sub total", "grand total", "total amount", "invoice total",
        "price net", "tax in", "amount in words", "hsn/sac", "terms &",
        "thank you", "bank name", "account name", "ifsc", "gstin", "phone",
        "account:", "due date", "invoice no", "billed to", "ship to",
    )
    for ln in lines:
        low = ln.lower()
        if any(w in low for w in skip_words):
            continue
        if re.search(r"\b(?:description|price|quantity|qty|amount|hsn)\b", low) and len(re.findall(r"\d+", ln)) <= 1:
            continue

        # Pattern A: Item description + optional HSN + optional qty + price + total
        mA = re.search(
            r"^(?:\d+\s+)?([A-Za-z0-9\s\"&./+-]+?)\s+(?:\d{6,8}\s+)?(?:(\d+)\s*(?:Nos|Set|Pcs|Units?|Kg)?\s+)?[$₹€£¥]?\s*([\d,.]+)\s+[$₹€£¥]?\s*([\d,.]+)\s*[$₹€£¥]?$",
            ln,
        )
        if mA:
            desc, qty_str, price_str, total_str = mA.groups()
            desc = desc.strip()
            has_currency_or_decimal = any(sym in ln for sym in ("$", "₹", "€", "£", "¥", "."))
            if (
                len(desc) > 2
                and has_currency_or_decimal
                and not any(k in desc.lower() for k in ["total", "date", "cgst", "sgst", "igst", "sub", "amount", "billed to", "state code"])
            ):
                try:
                    p_val = float(price_str.replace(",", ""))
                    t_val = float(total_str.replace(",", ""))
                    calc_qty = int(qty_str) if qty_str else (int(round(t_val / p_val)) if p_val > 0 and t_val >= p_val else 1)
                except Exception:
                    calc_qty = int(qty_str) if qty_str else 1

                items.append({
                    "description": desc,
                    "price": f"{currency}{price_str.strip()}",
                    "quantity": max(1, calc_qty),
                    "total": f"{currency}{total_str.strip()}",
                })
                continue

        # Pattern B: Item 1 $100 1 $100
        mB = re.search(r"^([A-Za-z0-9\s\"&./+-]+?)\s+[$₹€£¥]?\s*([\d,.]+)\s+(\d+)\s+[$₹€£¥]?\s*([\d,.]+)\s*[$₹€£¥]?$", ln)
        if mB:
            desc, price_str, qty_str, total_str = mB.groups()
            desc = desc.strip()
            if len(desc) > 2 and not any(k in desc.lower() for k in ["total", "date", "cgst", "sgst", "igst", "sub", "amount", "billed to"]):
                items.append({
                    "description": desc,
                    "price": f"{currency}{price_str.strip()}",
                    "quantity": int(qty_str),
                    "total": f"{currency}{total_str.strip()}",
                })

    if not items and total:
        items.append({
            "description": "General Invoice Items / Services",
            "price": total,
            "quantity": 1,
            "total": total,
        })

    result_dict = {
        "invoice_number": inv_num,
        "invoice_date": inv_date,
        "due_date": due_date,
        "vendor_name": vendor_name,
        "subtotal": subtotal,
        "tax": tax,
        "total": total,
        "billed_to": {
            "name": billed_to_name,
            "address": billed_to_address,
            "account": account_num,
        },
        "items": items,
    }
    return json.dumps(result_dict, indent=4)


def extract_invoice_data(invoice_text: str, output_path: Optional[str] = None) -> str:
    """
    Extract structured invoice JSON using OpenRouter LLM,
    with automatic secondary model fallback and offline regex parser failover.
    """
    if is_ocr_error(invoice_text):
        fallback_json = _empty_invoice_json()
        if output_path:
            p = Path(output_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(fallback_json, encoding="utf-8")
        return fallback_json

    result = None
    prompt = f"""You are an invoice data extraction AI.
Extract information from the invoice text below and return ONLY a valid JSON object.
Use EXACTLY these field names — no variations allowed:

{{
  "invoice_number": "string or null",
  "invoice_date": "YYYY-MM-DD or null",
  "due_date": "YYYY-MM-DD or null",
  "vendor_name": "vendor or company name issuing invoice or null",
  "subtotal": "subtotal with currency symbol e.g. $800 or null",
  "tax": "tax amount with currency symbol e.g. $100 or null",
  "total": "grand total with currency symbol e.g. $900 or null",
  "billed_to": {{
    "name": "customer full name or null",
    "address": "full address as string or null",
    "account": "account number or null"
  }},
  "items": [
    {{
      "description": "item name",
      "price": "unit price as string",
      "quantity": number,
      "total": "line total as string"
    }}
  ]
}}

Rules:
- Return ONLY raw JSON. No markdown, no code fences, no explanation.
- If a field is missing from the invoice, use null.
- Items must be a list even if only one item exists.
- "total" is the grand total of the invoice.

Invoice Text:
{invoice_text}
"""

    models_to_try = [
        "meta-llama/llama-3.1-8b-instruct",
        "openai/gpt-4o-mini",
    ]

    for model_name in models_to_try:
        try:
            response = client.chat.completions.create(
                model=model_name,
                messages=[
                    {"role": "system", "content": "You are a precise invoice data extraction assistant. Always return valid JSON only."},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=1500,
            )
            raw_content = response.choices[0].message.content
            if raw_content and raw_content.strip():
                result = raw_content.strip()
                break
        except Exception as exc:
            err_msg = str(exc).lower()
            print(f"API call with {model_name} failed: {type(exc).__name__} - {exc}")
            if any(k in err_msg for k in ["connection", "auth", "api_key", "401", "dummy"]):
                break

    if result:
        cleaned = result.strip()
        fenced = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.IGNORECASE | re.DOTALL)
        if fenced:
            cleaned = fenced.group(1).strip()
        if not cleaned.startswith("{"):
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start != -1 and end != -1 and end > start:
                cleaned = cleaned[start : end + 1]

        try:
            parsed = json.loads(cleaned)
            if not isinstance(parsed, dict):
                raise ValueError("LLM output JSON root is not an object")
            result = json.dumps(parsed, indent=4)
        except Exception as json_err:
            print(f"Warning: LLM returned invalid JSON ({json_err}). Using regex fallback parser.")
            result = run_fallback_parser(invoice_text)
    else:
        result = run_fallback_parser(invoice_text)

    if output_path and result:
        try:
            output_file = Path(output_path)
            output_file.parent.mkdir(parents=True, exist_ok=True)
            output_file.write_text(result, encoding="utf-8")
        except Exception as write_err:
            print(f"Warning: could not write extracted JSON file: {write_err}")

    return result


if __name__ == "__main__":
    sample_path = "data/invoices/invoice.png"
    text = extract_text(sample_path)
    res = extract_invoice_data(text)
    Path("data/output").mkdir(parents=True, exist_ok=True)
    Path("data/output/extracted_invoice.json").write_text(res, encoding="utf-8")
    print("✅ Invoice data extracted and saved successfully!")
    print(res[:300])
