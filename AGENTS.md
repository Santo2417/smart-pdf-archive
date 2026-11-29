# AGENTS.md

## Project objectives and scope

Build a local-first application for organizing and searching a user's PDF archive. The planned application uses Python 3 and Streamlit, extracts text from PDFs, applies local OCR when needed, stores searchable metadata and processing history in SQLite, and provides a usable interface for importing, reviewing, and finding documents.

The following files and directories currently exist: `AGENTS.md`, `README.md`, `REQUIREMENTS.md`, `PROJECT_STRUCTURE.md`, `PROJECT_STRUCTURE_OVERVIEW.md`, `.gitignore`, `requirements.txt`, `src/smart_pdf_archive/` (with `__init__.py`, `config.py`, and `pdf_intake.py`), and `tests/` (with `conftest.py`, `test_config.py`, and `test_pdf_intake.py`). Other application modules and runtime data directories shown in the planned structure below have not yet been implemented. Future implementation must follow the user's approved requirements and proceed only with approval for each development phase. Keep each change focused on the requested development phase. Do not begin application implementation until the user approves it.

## Core architecture and technology

- Use Python 3 for application logic and Streamlit for the user interface.
- Use PyMuPDF (`fitz`) to inspect PDFs, extract embedded text, and render pages as needed.
- Use the local Tesseract executable for OCR, called through an appropriate Python wrapper such as `pytesseract`. OCR must run on the user's machine; do not send document content to a hosted OCR or AI service.
- Use Pillow for image handling and preprocessing needed by OCR.
- Use SQLite for the searchable document index and audit history. Keep database access behind a small data-access layer and use parameterized SQL.
- Use pytest for automated tests. Keep tests deterministic and independent of private user documents.

Do not add external AI APIs, hosted document processing, telemetry that includes document content, or other network processing of files.

## Planned directory structure

Use this layout as the project grows. Add only directories and files needed for an approved phase.

```text
smart-pdf-archive/
├── AGENTS.md
├── README.md
├── requirements.txt             # or pyproject.toml, choose one dependency manifest
├── app.py                       # Streamlit entry point
├── src/
│   └── smart_pdf_archive/
│       ├── __init__.py
│       ├── config.py
│       ├── pdf_intake.py             # read-only Phase 3 validation and inspection
│       ├── database.py
│       ├── pdf_processing.py
│       ├── ocr.py
│       ├── file_storage.py
│       └── audit.py
├── tests/
│   ├── conftest.py
│   ├── test_pdf_processing.py
│   ├── test_ocr.py
│   ├── test_database.py
│   └── test_file_storage.py
└── data/                        # runtime data; exclude private documents and databases from Git
```

The exact module boundaries may be adjusted when implementation begins, but preserve separation between UI, PDF/OCR processing, persistence, file operations, and audit recording. Never commit actual archive documents, OCR output containing private content, runtime databases, credentials, or local configuration.

## Python style and naming

- Follow PEP 8 and use four spaces for indentation.
- Keep functions and modules focused; use type hints for public functions and non-obvious data structures.
- Use descriptive `snake_case` for modules, functions, variables, and test names; `PascalCase` for classes; and `UPPER_SNAKE_CASE` for constants.
- Name tests `test_<behavior>.py`; name test functions `test_<expected_behavior>`.
- Prefer explicit errors and clear logging that does not reveal document contents, extracted text, or sensitive paths.
- Add comments to explain non-obvious decisions, not to restate code.

## Dependencies and virtual environments

- Use a project-local virtual environment named `.venv`; do not commit it.
- Declare Python package dependencies in one project manifest (`requirements.txt` or `pyproject.toml`) and keep versions or constraints deliberate and reviewable.
- Do not install dependencies unless the user explicitly asks. Document setup commands when the project is ready for implementation.
- Tesseract is a separate local system dependency. Document installation and configuration for supported operating systems; detect a missing executable and show a useful local setup message.
- Keep secrets and machine-specific paths out of source control. Provide safe examples for configuration without real credentials or user paths.

## Application startup and testing commands

Once an approved implementation provides the referenced entry point and tests, the expected commands from the repository root are:

```bash
python -m venv .venv
# Activate .venv using the command appropriate for the current shell.
python -m pip install -r requirements.txt
streamlit run app.py
python -m pytest
```

These are planned commands; do not create source code, install packages, or claim the commands work until the corresponding files and dependencies exist. Prefer invoking Python and pytest through the active environment.

## Security and confidential document handling

- Process documents locally. Never use external AI APIs or send PDF contents, extracted text, OCR images, filenames, or metadata to external services.
- Treat PDFs, filenames, metadata, and OCR output as untrusted input. Avoid rendering unescaped document-provided text as HTML or executable content.
- Never overwrite or delete an original document. Keep originals read-only from the application's perspective. Write generated derivatives, previews, and OCR artifacts only to a distinct managed location, with clear linkage to the original.
- Never rename or move documents without explicit user approval for that specific operation.
- Never fabricate missing metadata. Store absent or uncertain values as unknown/empty and distinguish extracted values from user-supplied values.
- Prevent path traversal: resolve and validate paths against configured archive or managed-output roots; reject absolute paths, parent-directory escapes, symlink escapes, and unexpected path separators where applicable. Do not construct paths directly from untrusted names.
- Do not expose document contents in logs, error messages, analytics, or audit records. Log stable IDs and operation status where possible.
- Restrict access to runtime databases, OCR outputs, temporary renders, and backups according to the user's operating-system account. Clean up temporary artifacts safely.
- Do not disable security checks to make a document import succeed. Fail closed and report a useful, non-sensitive error.

## PDF validation and OCR requirements

- Validate files before processing: check the expected PDF signature/format, enforce configurable size and page-count limits, and handle malformed, truncated, encrypted, or unsupported files without crashing the application.
- Do not rely on filename extensions alone to identify PDFs. Use PyMuPDF to open and inspect the document, and close document handles reliably.
- Prefer embedded text extraction when the PDF contains usable text. Use OCR locally only for pages with absent or unusable text, unless the user explicitly chooses otherwise.
- Render only the pages needed for OCR, at a documented and bounded resolution. Apply Pillow preprocessing only as needed, and avoid retaining intermediate images longer than necessary.
- Configure OCR language explicitly and report missing Tesseract or language data clearly. Preserve page boundaries and associate extracted text with its source page.
- Record processing state and errors without treating OCR output as verified truth. Version 1 search must use metadata only. Never store or index extracted PDF text or OCR output. Treat extracted and OCR text as temporary processing data and discard it after metadata extraction, including on error paths. Preserve provenance and uncertainty for metadata fields, not document text.
- Test text-based, scanned, mixed-content, empty, malformed, encrypted, and oversized PDFs using synthetic fixtures. Do not use real confidential documents in tests.

## Database and file operation rules

- Keep SQLite schema changes explicit, versioned, and recoverable. Use transactions for related writes and parameterized queries for all user-controlled values.
- Store only metadata needed for the archive's approved features. Avoid copying source documents into the database.
- Use stable internal document identifiers; do not use a filename as the sole identity key.
- Maintain an audit history for imports, processing attempts, OCR status, metadata edits, approved file operations, and failures. Record timestamp, action, document identifier, outcome, and relevant non-sensitive details. Never store document text or secrets in the audit trail.
- Ensure audit writes are consistent with the operation they describe; handle partial failures clearly.
- For generated files, avoid collisions and use safe, deterministic naming or generated identifiers. Verify destination containment before writing.
- Use atomic writes where practical, close file and database handles, and leave originals unchanged on errors.
- Backups and deletion/retention features must be designed so they cannot silently remove or alter originals. Obtain explicit approval before any operation that moves, renames, overwrites, or deletes user documents.

## Git workflow

- Work on the requested branch and check the current branch and working tree before making changes.
- Keep commits focused, with clear imperative messages describing the change.
- Review the diff and verify that only intended files are included before committing or opening a pull request.
- Never commit source documents, sample documents containing personal data, OCR text from real documents, local databases, virtual environments, caches, credentials, or generated private content.
- Do not rewrite shared history or force-push without explicit approval.
- Do not modify this guidance or broaden the task scope without user direction.

## Development phases and verification requirements

Proceed in small, reviewable phases, and wait for user approval before starting application implementation:

1. **Requirements and design:** confirm workflows, privacy defaults, supported platforms, limits, metadata fields, and retention behavior.
2. **Project foundation:** add the approved dependency manifest, configuration, ignore rules, and minimal package/test structure.
3. **Safe PDF intake:** implement validation and read-only inspection; verify originals remain byte-for-byte unchanged.
4. **Text extraction and OCR:** implement embedded-text extraction and local, bounded OCR with provenance.
5. **Persistence and audit:** add versioned SQLite schema, parameterized data access, and audit history.
6. **Streamlit interface:** add import, status, search, and review flows without unsafe file operations.
7. **Hardening and documentation:** verify path containment, error handling, privacy, and setup instructions.

For each implementation phase, add or update focused pytest coverage and run the relevant tests. Before considering a phase complete, review the diff, run the full test suite (`python -m pytest`), verify the documented startup command where dependencies are available, and confirm no original documents were modified or included. Report checks that could not be run and why. Do not add or run tests as part of a documentation-only task unless requested.
