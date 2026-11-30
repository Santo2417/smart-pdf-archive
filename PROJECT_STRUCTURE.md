# Smart PDF Archive Assistant — Proposed Project Structure

> **Status:** Phase 3 intake is implemented and passed its prior parser-backed CI run. Phase 4 text/OCR implementation and tests are present in the current working tree; Phase 4 parser/OCR verification is pending. Later-phase components remain proposed.

## Existing repository files

```text
smart-pdf-archive/                         (repository root)
├── .github/workflows/phase3-pdf-intake.yml [EXISTS; parser and OCR CI]
├── .gitignore                             [EXISTS]
├── AGENTS.md                              [EXISTS]
├── PROJECT_STRUCTURE.md                   [EXISTS]
├── PROJECT_STRUCTURE_OVERVIEW.md           [EXISTS]
├── README.md                              [EXISTS; Phase 4 scope and verification notes]
├── REQUIREMENTS.md                        [EXISTS]
├── requirements.txt                       [EXISTS]
├── src/
│   └── smart_pdf_archive/
│       ├── __init__.py                    [EXISTS]
│       ├── config.py                      [EXISTS]
│       ├── pdf_intake.py                  [EXISTS; Phase 3]
│       ├── metadata.py                    [EXISTS; Phase 4 candidates/provenance]
│       ├── ocr.py                         [EXISTS; Phase 4 bounded OCR adapter]
│       └── pdf_processing.py              [EXISTS; Phase 4 transient processing]
└── tests/
    ├── conftest.py                        [EXISTS]
    ├── test_config.py                     [EXISTS]
    ├── test_metadata.py                    [EXISTS; candidate limits, provenance, and privacy]
    ├── test_pdf_intake.py                 [EXISTS; Phase 3]
    ├── test_pdf_processing.py             [EXISTS; Phase 4 synthetic processing tests]
    └── test_ocr.py                        [EXISTS; unit and synthetic real OCR integration tests]
```

## Proposed application structure

This is the proposed application layout. Paths labeled **existing** are implemented; paths labeled **proposed** remain future work. Module boundaries can be adjusted during an approved implementation phase.

```text
smart-pdf-archive/
├── AGENTS.md                              [existing guidance]
├── README.md                              [existing; Phase 4 scope and verification notes]
├── requirements.txt                       [existing dependency manifest]
├── app.py                                 [proposed Streamlit entry point]
├── src/
│   └── smart_pdf_archive/                 [proposed Python package]
│       ├── __init__.py                    [existing]
│       ├── config.py                      [existing local settings and processing limits]
│       ├── pdf_intake.py                  [existing Phase 3 read-only validation and inspection]
│       ├── database.py                    [proposed SQLite data-access layer]
│       ├── pdf_processing.py              [existing Phase 4 transient processing]
│       ├── ocr.py                          [existing Phase 4 local OCR adapter]
│       ├── metadata.py                     [existing Phase 4 metadata candidates]
│       ├── naming.py                       [proposed filename and folder recommendations]
│       ├── file_storage.py                 [proposed safe file-operation boundary]
│       └── audit.py                        [proposed non-sensitive audit recording]
├── tests/                                 [automated tests]
│   ├── conftest.py                        [existing test configuration]
│   ├── test_config.py                     [existing configuration tests]
│   ├── test_metadata.py                   [existing candidate limits, provenance, and privacy tests]
│   ├── test_pdf_intake.py                 [existing Phase 3 synthetic intake tests]
│   ├── test_pdf_processing.py             [existing Phase 4 synthetic processing tests]
│   ├── test_ocr.py                        [existing unit and real OCR integration tests]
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
- **Text extraction (`pdf_processing.py`, PyMuPDF / `fitz`)** — Uses the exact byte snapshot validated by Phase 3. It assesses text page by page and invokes OCR only when text is absent or unusable. Full extracted text is not included in results, persisted, or indexed.
- **Local OCR (`ocr.py`, Tesseract, `pytesseract`)** — Local OCR uses `ind+eng`, 150 DPI, maximum 4,096 pixels per dimension and 12 megapixels, 30 seconds per page, and one shared 15-minute document deadline. The deadline is checked after setup/rendering and before OCR. Synchronous PyMuPDF rendering cannot be safely interrupted; geometry bounds and post-render checks limit raster resources but do not promise a hard render timeout. Missing executable or language data becomes a safe status. No hosted OCR or AI service receives document data.
- **Metadata extraction (`metadata.py`)** — Emits explicitly labelled candidates with source, page, confidence evidence, and unverified status. It does not invent values or claim candidates are authoritative.
- Candidate value limits are: document number 128 characters; date 64; title 512; category 128; institution and author 256. Overlong candidates are discarded whole instead of truncated.
- **Filename and folder recommendations (`naming.py`)** — Suggests safe names and destinations from reviewed metadata. Suggestions do not themselves rename or move anything; paths must be contained within configured roots and protected from traversal and symlink escapes.
- **Manual approval and file operations (`file_storage.py`)** — Requires explicit user approval for each move or rename, and approval before any overwrite or deletion. Originals are read-only from the application's perspective; generated outputs go to a separate managed location and writes should be atomic where practical.
- **SQLite metadata and audit records (`database.py`, `audit.py`)** — Stores only needed metadata, processing state, provenance, and audit events using stable document IDs, transactions, and parameterized SQL. Audit records exclude document text, secrets, and sensitive paths.
- **Security and original-file preservation** — Applies throughout: process locally, validate untrusted input, fail closed on safety checks, keep originals unchanged on errors, limit temporary artifact retention, and avoid content in logs.
- **Automated tests (`tests/`)** — `test_metadata.py` checks exact and over-limit candidates from embedded text, OCR, and PDF metadata; provenance and unverified status; conflict retention; and rejected-value privacy. The suite also uses synthetic PDFs for safe intake, text quality, OCR fallback, processing failures, and an image-only real Tesseract integration test requiring both language data. Phase 3 parser tests passed in a prior CI run; Phase 4 tests have not yet run in CI. The latest local run skipped 14 parser-dependent tests because Windows could not import PyMuPDF (`No module named 'mupdf'`). Tests do not use private documents.

This design follows the staged workflow in `AGENTS.md`; application implementation should begin only after the user approves the requirements and implementation phase.
