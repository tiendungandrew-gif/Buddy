# CV intake and OCR

## Run with Docker

1. Copy `.env.example` to `.env` and configure the services you use.
2. Run `docker compose up -d --build backend` from the repository root.
   Docker installs Tesseract with Vietnamese/English data and LibreOffice.
   The backend applies `alembic upgrade head` before starting; a migration
   failure prevents startup instead of serving against an incompatible schema.
3. In `src/frontend`, run `npm install` and `npm run dev`.
   The frontend proxies to `http://localhost:8000` by default. If you override
   `BACKEND_URL` in `.env.local`, point it to the backend you just built.
4. Follow README setup instructions for HR accounts and requirement sets.
   Existing data is retained; no personal CVs or local database dumps are included.

Outside Docker, install requirements.txt, Tesseract with vie/eng language data,
and LibreOffice, then run `alembic upgrade head` before starting the backend.

## Behavior

PDF text extraction preserves column and ruled-table layout. Pages without useful
text fall back to local OCR; mixed native/scanned documents are processed per page.
DOCX text and tables are read directly, with LibreOffice conversion for scans.
PNG/JPEG/WEBP/TIFF are also supported. Reader processes have time, page and pixel
limits; errors are surfaced as intake flags rather than silently dropping pages.
Low-confidence OCR blocks account creation until HR reviews and acknowledges it.

Portrait extraction detects a single frontal face locally, including on scanned
PDF pages. Ambiguous or undetected faces retain the manual photo task. On creation,
the portrait is stored on the employee record and displayed in the account avatar.
Old batches are not reprocessed automatically. Face detection, complex layouts,
blurred scans and rotated pages can still require manual review.

## Checks

Run `PYTHONPATH=src pytest tests/test_intake` in a configured Python environment.
`scripts/evaluate_cv_reader.py` generates and checks synthetic layout/OCR fixtures;
it contains no employee CVs. On a fresh checkout, generate frontend route types with `npx next typegen`,
then check with `npx tsc --noEmit` (both in `src/frontend`).
