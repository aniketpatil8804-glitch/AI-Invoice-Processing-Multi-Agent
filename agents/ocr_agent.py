import io
import os
import shutil
from pathlib import Path

import pandas as pd
from PIL import Image, ImageOps
import pytesseract
from pypdf import PdfReader


OCR_ERROR_PREFIXES = (
    "[Error:",
    "[Error reading",
    "[OCR Error",
    "[OCR extracted empty",
    "[Empty or Scanned",
    "[Excel file is empty",
    "[CSV file is empty",
)


def is_ocr_error(text: str) -> bool:
    """Return True if OCR/text extraction produced an error or empty placeholder."""
    if not text or not text.strip():
        return True
    stripped = text.strip()
    return any(stripped.startswith(prefix) for prefix in OCR_ERROR_PREFIXES)


def _configure_tesseract() -> None:
    """Locate Tesseract binary from env var, PATH, or standard Windows install paths."""
    custom_cmd = os.getenv("TESSERACT_CMD")
    if custom_cmd and os.path.exists(custom_cmd):
        pytesseract.pytesseract.tesseract_cmd = custom_cmd
        return

    which_cmd = shutil.which("tesseract")
    if which_cmd and os.path.exists(which_cmd):
        pytesseract.pytesseract.tesseract_cmd = which_cmd
        return

    common_paths = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        os.path.expanduser(r"~\AppData\Local\Programs\Tesseract-OCR\tesseract.exe"),
        os.path.expanduser(r"~\AppData\Local\Tesseract-OCR\tesseract.exe"),
    ]
    for path in common_paths:
        if os.path.exists(path):
            pytesseract.pytesseract.tesseract_cmd = path
            return


_configure_tesseract()


def _ocr_pil_image(image: Image.Image) -> str:
    """Normalize orientation/color mode and run Tesseract OCR on a PIL Image."""
    try:
        image = ImageOps.exif_transpose(image)
    except Exception:
        pass
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    return pytesseract.image_to_string(image)


def _excel_to_text(file_path: Path) -> str:
    """Convert an Excel (.xlsx / .xls / .xlsm) workbook into structured plain text."""
    try:
        engine = "openpyxl" if file_path.suffix.lower() in (".xlsx", ".xlsm") else "xlrd"
        sheets = pd.read_excel(file_path, sheet_name=None, engine=engine, dtype=str)
        parts = []
        for sheet_name, df in sheets.items():
            df = df.dropna(how="all").dropna(axis=1, how="all").fillna("")
            if df.empty:
                continue
            parts.append(f"=== Sheet: {sheet_name} ===")
            if len(df.columns) == 2:
                for _, row in df.iterrows():
                    key = str(row.iloc[0]).strip()
                    val = str(row.iloc[1]).strip()
                    if key:
                        parts.append(f"{key}: {val}")
            else:
                parts.append(df.to_csv(index=False, sep="\t"))
        return "\n".join(parts) if parts else "[Excel file is empty or could not be read]"
    except Exception as exc:
        return f"[Error reading Excel file: {exc}]"


def _csv_to_text(file_path: Path) -> str:
    """Convert a CSV file into plain text preserving structure."""
    try:
        df = pd.read_csv(file_path, dtype=str).dropna(how="all").dropna(axis=1, how="all").fillna("")
        if df.empty:
            return "[CSV file is empty]"
        if len(df.columns) == 2:
            parts = []
            for _, row in df.iterrows():
                key = str(row.iloc[0]).strip()
                val = str(row.iloc[1]).strip()
                if key:
                    parts.append(f"{key}: {val}")
            return "\n".join(parts)
        return df.to_csv(index=False, sep="\t")
    except Exception as exc:
        return f"[Error reading CSV file: {exc}]"


def extract_text(
    image_path: str,
    output_path: str = "data/output/ocr_output.txt",
) -> str:
    """
    Extract plain text from invoices in supported formats:
    - Images: PNG, JPG, JPEG, TIFF, BMP, WEBP (Tesseract OCR)
    - PDFs: Selectable text via pypdf + fallback OCR on embedded images
    - Excel: XLSX, XLS, XLSM
    - CSV: Comma/tab separated files
    """
    file_path = Path(image_path)
    if not file_path.exists():
        text = f"[Error: File not found at {image_path}]"
    else:
        suffix = file_path.suffix.lower()

        if suffix in (".xlsx", ".xls", ".xlsm"):
            text = _excel_to_text(file_path)

        elif suffix == ".csv":
            text = _csv_to_text(file_path)

        elif suffix == ".pdf":
            try:
                reader = PdfReader(file_path)
                text_parts = []
                for page in reader.pages:
                    page_text = page.extract_text()
                    if page_text and page_text.strip():
                        text_parts.append(page_text)
                text = "\n".join(text_parts)

                # Fallback for scanned PDFs: OCR embedded images
                if not text.strip():
                    ocr_parts = []
                    for page in reader.pages:
                        for img_obj in getattr(page, "images", []):
                            try:
                                with Image.open(io.BytesIO(img_obj.data)) as img:
                                    img_text = _ocr_pil_image(img)
                                    if img_text and img_text.strip():
                                        ocr_parts.append(img_text)
                            except Exception:
                                continue
                    text = "\n".join(ocr_parts) if ocr_parts else "[Empty or Scanned PDF - No embedded text found]"
            except Exception as exc:
                text = f"[Error reading PDF: {exc}]"

        else:
            try:
                with Image.open(file_path) as image:
                    text = _ocr_pil_image(image)
                if not text or not text.strip():
                    text = f"[OCR extracted empty text from {file_path.name}]"
            except Exception as exc:
                text = (
                    f"[OCR Error / Tesseract Not Found: {exc}]\n"
                    f"File: {file_path.name}\n"
                    "Please ensure Tesseract-OCR is installed or set TESSERACT_CMD in environment."
                )

    if output_path:
        try:
            output_file = Path(output_path)
            output_file.parent.mkdir(parents=True, exist_ok=True)
            output_file.write_text(text, encoding="utf-8")
        except Exception as write_exc:
            print(f"Warning: could not write OCR output file {output_path}: {write_exc}")

    return text


if __name__ == "__main__":
    sample_path = "data/invoices/invoice.png"
    extracted_text = extract_text(sample_path)
    print("OCR / Extraction Completed Successfully!")
    print(extracted_text[:300])
