# Smart PDF Archive — Structure Overview

> **OVERALL DESIGN: PROPOSED. PHASE 3 PDF INTAKE: IMPLEMENTED.**

## Existing repository files

```text
smart-pdf-archive/
├── .gitignore
├── AGENTS.md
├── PROJECT_STRUCTURE.md
├── PROJECT_STRUCTURE_OVERVIEW.md
├── README.md
├── REQUIREMENTS.md
├── requirements.txt
├── src/smart_pdf_archive/
│   ├── __init__.py
│   ├── config.py
│   └── pdf_intake.py
└── tests/
    ├── conftest.py
    ├── test_config.py
    └── test_pdf_intake.py
```

## Proposed application structure

```text
smart-pdf-archive/
├── app.py                 Streamlit interface
├── src/                   Phase 3 pdf_intake exists; later modules planned
├── tests/                 Config and synthetic PDF intake tests exist
├── requirements.txt       Existing Python dependency manifest
└── data/                  Runtime data (private files excluded from Git)
```

## Planned workflow

```text
PDF Import → Validation [Phase 3] → Text Extraction/OCR [planned] → Metadata
     → Recommendations → Manual Approval → SQLite/Audit
```

- Extract embedded text with PyMuPDF; use local Tesseract via `pytesseract` for pages needing OCR.
- Validate metadata and suggest filenames/folders for user review.
- Require manual approval before file operations. Preserve originals; keep SQLite metadata and non-sensitive audit records local.
