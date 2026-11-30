# Smart PDF Archive Assistant — Requirements and Design Draft

**Status:** Phase 1 requirements approved. Phase 2 foundation implemented and tested. Phase 3 intake implementation is present; its parser-backed CI verification passed on the prior main revision (31 passed, no skips), while the local Windows native extension remains blocked by Application Control. Phase 4 text/OCR implementation and synthetic/integration tests are present in the current working tree. Phase 4 parser/OCR tests have not yet been verified in this Windows environment, and the updated Phase 4 GitHub Actions workflow has not yet run. This document records the approved v1 baseline. Remaining decisions are marked **Open** and must be reviewed before the affected implementation phase.

## Purpose and scope

Build a local-first application for organizing, reviewing, and searching a user's PDF archive. The planned interface is Streamlit, application logic is Python 3, PDF inspection and embedded-text extraction use PyMuPDF, OCR is local through Tesseract and `pytesseract`, and searchable metadata and processing history use SQLite.

The initial feature path is:

1. Import a PDF and validate its actual format and safety limits.
2. Temporarily extract usable embedded text; OCR only pages without usable text. Discard all extracted and OCR text after metadata extraction, including on error paths.
3. Extract candidate metadata while preserving its source and uncertainty. Do not store extracted or OCR text as searchable content or index it in SQLite.
4. Present metadata and filename/folder recommendations for review.
5. Require explicit approval before any move or rename.
6. Store searchable metadata, field provenance, processing status, and non-sensitive audit events locally in SQLite. Do not store document text or OCR text there.

## Approved v1 baseline

- **Platform and Python:** Windows 10/11, 64-bit; Python 3.11–3.13.
- **PDF limits:** 50 MB maximum size and 500 pages by default; both limits are configurable. For Phase 3, MB uses a binary boundary: 1 MB = 1,048,576 bytes, the exact size limit is accepted, and larger files are rejected.
- **OCR languages:** Local Tesseract languages Indonesian (`ind`) and English (`eng`).
- **Phase 4 OCR bounds:** Render at 150 DPI; reject rendered pages above 4,096 pixels in either dimension or 12,000,000 pixels total. Limit OCR to 30 seconds per page and 15 minutes per document.
- **Search:** Metadata-only. Full-text PDF search is out of scope.
- **Storage locations:** The user configures the archive location and a separate managed-output location.
- **Originals:** The application must never modify, move, or delete original PDFs.
- **Database and backups:** Local SQLite; backups are the user's manual responsibility for v1.
- **Temporary text:** Extracted PDF text and OCR data may be used temporarily to identify candidate metadata, then must be discarded after processing, including on error paths. They are never stored or indexed in SQLite.
- **Metadata fields:** Original filename; document title; document number (text, preserving leading zeros); document date; category; institution; author; page count; import date; processing status; metadata source/provenance; verification status.

## Confirmed privacy and safety requirements

- All PDF processing, OCR, metadata, and search remain local. Do not send files, text, images, filenames, or metadata to hosted AI, OCR, or document-processing services. Do not add content-bearing telemetry.
- Treat PDFs and extracted values as untrusted. Render document text safely and validate file paths against configured roots, including traversal and symlink escapes.
- Keep original PDFs read-only. The application must never modify, move, or delete them. Place any generated derivatives in the separate managed-output location.
- Do not invent metadata. Distinguish extracted values from user-entered values and represent missing or uncertain values as unknown/empty.
- Version 1 search is metadata-only. Users can search records by title, document number, date, category, institution/author, and original filename. Full-text search inside PDFs is out of scope.
- Local OCR may temporarily help identify candidate metadata. Extracted PDF text and OCR data must not be stored as searchable content or indexed in SQLite; discard both after processing, including on error paths. Changing this policy requires a future approved requirement.
- SQLite stores metadata, field provenance, processing status, and non-sensitive audit events only.
- Do not put document contents, secrets, or sensitive paths in logs or audit events. Use stable document IDs and non-sensitive operation details.
- Use SQLite parameterized queries, transactions for related writes, and explicit, recoverable schema versions.
- Use only synthetic PDF fixtures for tests; do not use real confidential documents.
- Do not install dependencies unless explicitly requested. Use exactly one dependency manifest, `requirements.txt`.

## Workflow and review design

The user can import a PDF, see validation and processing status, review extracted metadata and its provenance, and search indexed records. **Version 1 search is metadata-only**: title, document number, date, category, institution/author, and original filename are searchable fields. Full-text search inside PDFs is out of scope. OCR may temporarily help identify candidate metadata, but extracted PDF text and OCR text are discarded after processing and never stored or indexed in SQLite. Filename and folder values are recommendations only. Any file operation is a separate, explicit user-approved action. Errors should be useful without exposing document contents; unsafe input fails closed.

## Decisions still open before affected later phases

| Decision | Current status |
|---|---|
| Metadata validation rules and category vocabulary | **Open**; preserve provenance and unknown values. The approved fields and document-number text handling are listed above. |
| Exact archive and managed-output paths | **Open**; users configure both locations. They must be checked for containment and separation before file operations are implemented. |
| OCR language selection per document and behavior when language data is missing | **Open**; supported v1 languages are Indonesian (`ind`) and English (`eng`); language must be explicit and missing data reported. |
| Retention for user-facing previews and non-OCR temporary renders | **Open**; OCR-rendered intermediates are temporary OCR data and must be discarded with extracted/OCR text after metadata extraction, including on error paths. |
| User workflows beyond import, review, and metadata search | **Open**; confirm before implementation. |

## Design boundaries for later phases

- **Phase 2 — Project foundation:** approved dependency manifest, configuration, ignore rules, and minimal package/test structure.
- **Phase 3 — Safe PDF intake (implemented):** content-signature and PyMuPDF validation, configurable byte/page bounds, read-only structural inspection, and synthetic tests confirming source bytes remain unchanged.
- **Phase 4 — Text extraction and OCR (implemented in current working tree; verification pending):** quality-assessed PyMuPDF extraction and bounded local Tesseract OCR with metadata provenance. The processing result contains metadata candidates and page status only, never full extracted/OCR text.
- **Phase 5 — Persistence and audit:** versioned SQLite schema, parameterized access, and non-sensitive audit history.
- **Phase 6 — Streamlit interface:** import, status, review, and search flows.
- **Phase 7 — Hardening and documentation:** path containment, failure handling, privacy checks, setup instructions, full test suite, and startup verification where dependencies are available.

Phase 5 and later have not started. Phase 4 parser-backed and real OCR integration verification remains pending; the updated CI workflow is prepared but has not run. Later phases must wait for review and explicit approval.
