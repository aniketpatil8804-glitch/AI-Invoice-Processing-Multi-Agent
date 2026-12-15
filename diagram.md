```mermaid

graph TD
    A[Upload Invoices: Images & PDFs] --> B[OCR & Text Extraction Agent]
    B --> C[Structured Field Extraction Agent]
    C --> D[Data Validation Agent]
    D --> E[Decision & Approval Agent]
    E --> F[Export Summary: CSV & ZIP of JSONs]

```