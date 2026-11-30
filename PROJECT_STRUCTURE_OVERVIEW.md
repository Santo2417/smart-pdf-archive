# Smart PDF Archive — Structure Overview

> **PHASE 3 INTAKE: IMPLEMENTED. PHASE 4 TEXT/OCR: IMPLEMENTED IN WORKING TREE; PARSER/OCR VERIFICATION PENDING. LATER PHASES: PROPOSED.**

## Existing repository files

```text
smart-pdf-archive/
├── .github/workflows/phase3-pdf-intake.yml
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
│   ├── pdf_intake.py
│   ├── metadata.py
│   ├── ocr.py
│   └── pdf_processing.py
└── tests/
    ├── conftest.py
    ├── test_config.py
    ├── test_metadata.py
    ├── test_pdf_intake.py
    ├── test_pdf_processing.py
    └── test_ocr.py
```

## Proposed application structure

```text
smart-pdf-archive/
├── app.py                 Streamlit interface
├── src/                   Phase 3 intake and Phase 4 processing modules exist
├── tests/                 Config, metadata, intake, processing, and OCR tests exist
├── requirements.txt       Existing Python dependency manifest
└── data/                  Runtime data (private files excluded from Git)
```

## Planned workflow

```text
PDF Import → Validation [Phase 3] → Text Extraction/OCR [Phase 4] → Metadata
     → Recommendations → Manual Approval → SQLite/Audit
```

- Extract embedded text with PyMuPDF; use local Tesseract via `pytesseract` for pages needing OCR.
- OCR bounds: 150 DPI, 4,096 px per dimension, 12 MP, 30 seconds per page, and 15 minutes per document. Extracted/OCR text is transient; only metadata candidates and page processing status are returned.
- `test_metadata.py` covers candidate limits, provenance, unverified status, conflicts, and privacy for rejected values. The latest local test run skipped 14 parser-dependent tests because PyMuPDF could not be imported (`No module named 'mupdf'`); Phase 4 parser/OCR verification remains pending.
- Validate metadata and suggest filenames/folders for user review.
- Require manual approval before file operations. Preserve originals; keep SQLite metadata and non-sensitive audit records local.
