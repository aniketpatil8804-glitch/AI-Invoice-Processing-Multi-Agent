# AI Invoice Processing & Field Validation Multi-Agent System

An end-to-end Multi-Agent system for scanning invoice documents (**Images, PDFs, Excel, and CSV**), extracting structured invoice fields, detecting **missing/blank fields** and **date/math errors**, and providing **actionable fix suggestions**.

## System Architecture

```mermaid
graph TD
    A[Upload Invoices: Images, PDFs, Excel, CSV] --> B[01 OCR & Parsing Agent]
    B --> C[02 Structured Data Extraction Agent]
    C --> D[03 Field Validation Agent]
    D --> E[04 Audit & Suggestions Agent]
    E --> F[Export Summary: CSV, Excel .xlsx & ZIP of JSONs]
```

## Features

- **Multi-Agent Pipeline**: LangGraph-orchestrated workflow across OCR, Extraction, Validation, and Audit Decision nodes.
- **Multi-Format Ingestion**: Supports PNG, JPG, JPEG, TIFF, BMP, WEBP, searchable/scanned PDFs, Excel (`.xlsx`, `.xls`, `.xlsm`), and `.csv` files.
- **Hybrid AI Extraction + Offline Fallback**: Uses OpenRouter LLMs (`meta-llama/llama-3.1-8b-instruct` with `openai/gpt-4o-mini` fallback) and automatically falls back to a local regex parser if offline or rate-limited.
- **Incomplete Field & Financial Audit**: Flags missing required fields, invalid calendar/chronological dates (`Due Date < Invoice Date`), line-item math errors (`Quantity × Price != Line Total`), and subtotal/tax mismatches (`Subtotal + Tax != Total`) across US, Indian, and European currency formats.
- **Parallel Batch Processing**: Processes up to 20 invoices concurrently via `ThreadPoolExecutor` with live progress tracking.
- **Interactive Streamlit Dashboard**: Displays Total Uploaded / Passed / Failed metrics, field-level audit cards with fix guidance, and one-click CSV, Excel (`.xlsx`), and ZIP exports.

## Prerequisites

- **Python 3.10+**
- **Tesseract OCR** (required for image and scanned-PDF OCR):
  - Windows: Install from [UB-Mannheim Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) or set `TESSERACT_CMD` in `.env`.
  - macOS: `brew install tesseract`
  - Linux: `sudo apt install tesseract-ocr`

## Setup & Installation

```bash
# 1. Clone the repository
git clone https://github.com/<your-username>/<your-repo-name>.git
cd <your-repo-name>

# 2. Create and activate a virtual environment
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
# source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment variables
cp .env.example .env
# Edit .env and add your OPENROUTER_API_KEY
```

## How to Run

### Option 1: Double-Click Launcher (Windows)
Double-click `run_app.bat` in the project root folder.

### Option 2: Streamlit Dashboard
```bash
.venv\Scripts\python.exe -m streamlit run app.py
```
Open `http://localhost:8501` in your browser.

### Option 3: LangGraph Workflow via CLI
```bash
.venv\Scripts\python.exe workflow.py data/invoices/invoice.png
```

### Option 4: Verify API Connection
```bash
.venv\Scripts\python.exe test_openrouter.py
```
