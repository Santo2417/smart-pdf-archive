# Smart PDF Archive Assistant

Local-first PDF metadata processing. Phase 3 read-only intake is implemented;
Phase 4 transient embedded-text processing and bounded local OCR are in the
current working tree. SQLite, Streamlit, full-text search, and archive file
operations are not implemented.

## Local OCR prerequisite

OCR uses a locally installed Tesseract executable and both `ind` and `eng`
language data. Install and configure these manually for Windows; the project
does not install system software or change Windows security settings. OCR is
limited to 150 DPI, 4,096 pixels per dimension, 12 megapixels, 30 seconds per
page, and 15 minutes per document. The shared document deadline is checked
after OCR setup and rendering and before OCR begins. PyMuPDF rendering is a
synchronous call with no safe cancellation mechanism in this design, so its
wall-clock duration cannot be hard-limited; page dimensions and pixel area are
rejected before allocation wherever geometry permits, with a post-render check.

Metadata candidates are rejected whole above these conservative limits:
document number 128 characters, document date 64, title 512, category 128,
institution 256, and author 256. These caps keep returned values metadata-sized;
overlong values are not truncated or exposed in errors or logs.

## Privacy

Extracted PDF and OCR text is temporary processing data used only to produce
metadata candidates. It is not included in processing results or stored/indexed.
The source PDF is opened read-only. Use synthetic PDFs for development tests.

## Verification

Run the test suite with `python -m pytest -q -rs`. The Phase 4 CI workflow
requires PyMuPDF, Tesseract, and both language data; its result is pending.
The local Windows Python environment may be unable to import PyMuPDF if the
native extension is blocked by Windows Application Control.
