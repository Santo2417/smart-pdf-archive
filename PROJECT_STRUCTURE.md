# Smart PDF Archive Assistant — Proposed Project Structure

> **Status:** Phase 3 safe PDF intake is implemented. The diagram still includes proposed later-phase components and is not a claim that the full system exists.

## Existing repository files

```text
smart-pdf-archive/                         (repository root)
├── .gitignore                             [EXISTS]
├── AGENTS.md                              [EXISTS]
├── PROJECT_STRUCTURE.md                   [EXISTS]
├── PROJECT_STRUCTURE_OVERVIEW.md           [EXISTS]
├── README.md                              [EXISTS; heading only]
├── REQUIREMENTS.md                        [EXISTS]
├── requirements.txt                       [EXISTS]
├── src/
│   └── smart_pdf_archive/
│       ├── __init__.py                    [EXISTS]
│       ├── config.py                      [EXISTS]
│       └── pdf_intake.py                  [EXISTS; Phase 3]
└── tests/
    ├── conftest.py                        [EXISTS]
    ├── test_config.py                     [EXISTS]
    └── test_pdf_intake.py                 [EXISTS; Phase 3]
```

## Proposed application structure

This is the proposed application layout. Paths labeled **existing** are implemented; paths labeled **proposed** remain future work. Module boundaries can be adjusted during an approved implementation phase.

```text
smart-pdf-archive/
├── AGENTS.md                              [existing guidance]
├── README.md                              [existing; currently heading only]
├── requirements.txt                       [existing dependency manifest]
├── app.py                                 [proposed Streamlit entry point]
├── src/
│   └── smart_pdf_archive/                 [proposed Python package]
│       ├── __init__.py                    [existing]
│       ├── config.py                      [existing local settings and processing limits]
│       ├── pdf_intake.py                  [existing Phase 3 read-only validation and inspection]
│       ├── database.py                    [proposed SQLite data-access layer]
│       ├── pdf_processing.py              [proposed PDF import, validation, and text extraction]
│       ├── ocr.py                          [proposed local OCR orchestration]
│       ├── metadata.py                     [proposed metadata extraction and validation]
│       ├── naming.py                       [proposed filename and folder recommendations]
│       ├── file_storage.py                 [proposed safe file-operation boundary]
│       └── audit.py                        [proposed non-sensitive audit recording]
├── tests/                                 [automated tests]
│   ├── conftest.py                        [existing test configuration]
│   ├── test_config.py                     [existing configuration tests]
│   ├── test_pdf_intake.py                 [existing Phase 3 synthetic intake tests]
│   ├── test_pdf_processing.py             [proposed future extraction tests]
│   ├── test_ocr.py                        [proposed OCR behavior tests]
│   ├── test_metadata.py                   [proposed metadata tests]
│   ├── test_database.py                   [proposed SQLite and audit tests]
│   └── test_file_storage.py               [proposed safe-operation tests]
└── data/                                  [proposed runtime location; private documents/databases excluded from Git]

                 ┌──────────────────────────────┐
                 │ Streamlit user interface     │
                 │ import, review, search       │
                 └──────────────┬───────────────┘
                                │ selected PDF
                                ▼
                 ┌──────────────────────────────┐
                 │ Import and validation        │
                 │ signature/format, size,      │
                 │ page limits, encrypted or    │
                 │ malformed file handling      │
                 └──────────────┬───────────────┘
                                ▼
                 ┌──────────────────────────────┐
                 │ Text processing              │
                 │ PyMuPDF embedded text first  │
                 │ scanned/empty pages → local  │
                 │ Tesseract via pytesseract    │
                 │ Pillow only as needed        │
                 └──────────────┬───────────────┘
                                ▼
                 ┌──────────────────────────────┐
                 │ Metadata extraction and      │
                 │ validation                   │
                 │ preserve provenance and      │
                 │ unknown/uncertain values     │
                 └──────────────┬───────────────┘
                                ▼
                 ┌──────────────────────────────┐
                 │ Filename and folder          │
                 │ recommendations             │
                 │ suggestions shown for review│
                 └──────────────┬───────────────┘
                                ▼
                 ┌──────────────────────────────┐
                 │ Manual user approval         │
                 │ required before each move,   │
                 │ rename, overwrite, or delete │
                 └──────────────┬───────────────┘
                                ▼
                 ┌──────────────────────────────┐
                 │ Approved file operations    │
                 │ safe destination checks;     │
                 │ originals remain read-only   │
                 └──────────────┬───────────────┘
                                ▼
                 ┌──────────────────────────────┐
                 │ SQLite metadata and audit    │
                 │ parameterized access, stable │
                 │ IDs, status and provenance;  │
                 │ no document text in audit    │
                 └──────────────────────────────┘

      Security and original-file preservation apply across every stage.
      Automated tests use deterministic synthetic PDFs, never private archives.
```

## Component notes

- **Streamlit user interface (`app.py`)** — Presents import, processing status, metadata review, and search flows. Document-provided text is treated as untrusted input and rendered safely.
- **PDF import and validation (`pdf_intake.py`)** — Checks the content signature, configured size and page-count bounds, encryption state, and structural readability in read-only mode. It returns size and page count only, does not extract text, and does not claim that an openable PDF is safe.
- **Text extraction (`PyMuPDF` / `fitz`)** — Planned for a later phase; Phase 3 uses PyMuPDF only to open and inspect PDF structure.
- **Local OCR (`ocr.py`, Tesseract, `pytesseract`)** — OCRs only pages without usable embedded text, on the user's machine. Rendering is bounded; Pillow preprocessing is optional and temporary. Missing Tesseract or language data is reported clearly. No hosted OCR or AI service receives document data.
- **Metadata extraction and validation (`metadata.py`)** — Records extracted and user-supplied values distinctly, preserves uncertainty, and leaves absent values unknown instead of inventing them.
- **Filename and folder recommendations (`naming.py`)** — Suggests safe names and destinations from reviewed metadata. Suggestions do not themselves rename or move anything; paths must be contained within configured roots and protected from traversal and symlink escapes.
- **Manual approval and file operations (`file_storage.py`)** — Requires explicit user approval for each move or rename, and approval before any overwrite or deletion. Originals are read-only from the application's perspective; generated outputs go to a separate managed location and writes should be atomic where practical.
- **SQLite metadata and audit records (`database.py`, `audit.py`)** — Stores only needed metadata, processing state, provenance, and audit events using stable document IDs, transactions, and parameterized SQL. Audit records exclude document text, secrets, and sensitive paths.
- **Security and original-file preservation** — Applies throughout: process locally, validate untrusted input, fail closed on safety checks, keep originals unchanged on errors, limit temporary artifact retention, and avoid content in logs.
- **Automated tests (`tests/`)** — The current suite defines deterministic synthetic tests for safe intake, including text-based, malformed, encrypted, empty, and size/page-boundary cases. Parser-dependent tests remain unverified on the local Windows environment because the PyMuPDF native extension is blocked. Scanned and mixed-content PDFs are design considerations for Phase 4 and future extraction/OCR test coverage; they are not covered by the current tests. Tests do not use private user documents.

This design follows the staged workflow in `AGENTS.md`; application implementation should begin only after the user approves the requirements and implementation phase.
