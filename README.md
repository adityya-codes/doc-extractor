# Receipt & Invoice Extractor

**Live Demo:** https://doc-extractor-rnms.onrender.com

A Python and FastAPI app that extracts structured data from scanned receipt images using Gemini, checks the math in Python, runs field-by-field evaluation on 30 real receipts from the SROIE dataset, and flags questionable receipts for manual review.

---

## How It Works

![System Architecture](assets/architecture.png)

1. Upload a receipt photo (or pick one of the 30 SROIE samples) in the web UI or CLI.
2. `app/extractor.py` sends the image to Gemini with a Pydantic schema so it returns JSON directly, retrying temporary errors (`429`, `500`, `503`, timeouts) with backoff (`1s`, `2s`, `4s`).
3. `app/schema.py` validates every field and type with Pydantic.
4. `app/checks.py` runs math and sanity checks (`PASS`, `WARN`, or `FAIL`), accounting for cash rounding (`±0.05`) and tax-inclusive receipts.
5. Clean receipts go to `output/approved/` and flagged ones go to `output/needs_review/` with the reason attached.
6. `scripts/eval.py` compares predictions against `samples/labels.json` and writes `eval_results.json`.

---

## Benchmark (`n = 30` SROIE Receipts)

Model: `gemini-3.5-flash-lite` (configured via `GEMINI_MODEL` in `.env`)

| Field | Accuracy |
|---|---|
| `total` | 30/30 (100.0%) |
| `date` | 29/30 (96.7%) |
| `company` | 28/30 (93.3%) |
| `address` | 24/30 (80.0%) |
| All 4 fields exact | 23/30 (76.7%) |

- Average time per receipt: `5.0s` (`2.1s` min, `11.0s` max). Around 94% of that time is the Gemini API call; Python validation and math checks take under `1 ms`.

### Effect of Handling Tax-Inclusive Receipts
| Check Version | `PASS` | `WARN` | `FAIL` |
|---|---|---|---|
| `subtotal + tax = total` only | 11 | 9 | 10 |
| Added `±0.05` rounding + tax-inclusive check | 15 | 15 | 0 |

---

## Bugs I Ran Into

- **Markdown fences breaking JSON:** Even when told to return only JSON, Gemini wrapped outputs in ```` ```json ... ``` ````, breaking `json.loads()`. Fixed by passing `response_mime_type="application/json"` and `response_schema=Receipt`.
- **Cash rounding false alarms:** Malaysian receipts round cash totals to the nearest 5 sen (for example, `33.92` becomes `33.90`). Strict equality failed those receipts, so I added `ROUNDING_TOLERANCE = 0.05` to separate rounding warnings from real math errors.
- **Tax-inclusive receipts failing on `n = 30`:** All 10 `FAIL` cases in the 30-receipt run actually had the right `total`. They were 6% GST-inclusive bills where `subtotal` already included tax (`26.60`, `tax: 1.51`, `total: 26.60`). Because math alone cannot prove `"Incl. GST"` was printed on the receipt, `app/checks.py` marks those as `WARN` for review while still failing impossible cases (`tax >= total`).
- **Math passing when text is wrong:** Receipt `X00016469612.jpg` passed all math checks (`9.0 == 9.0`), but Gemini changed `BOOK TA .K` to `BOOK TALK` and dropped `NO.53` from the address. Only field-level eval caught it.
- **Docker and upload security:** Added `.dockerignore` so `.env` and `.venv/` do not end up in Docker images, switched the container to a non-root user (`appuser`), blocked path traversal in sample URLs, verified uploaded image bytes with Pillow, and added per-IP rate limiting (`10/min`).

---

## Project Structure

```text
doc-extractor/
├── app/
│   ├── config.py          # Env vars, file paths, logging config
│   ├── schema.py          # Pydantic Receipt and LineItem models
│   ├── checks.py          # Math and sanity checks
│   ├── extractor.py       # Gemini call, retries, eval normalizers
│   └── api.py             # FastAPI routes, upload checks, rate limit
├── scripts/
│   ├── download_samples.py
│   ├── extract.py
│   ├── eval.py
│   └── review.py
├── tests/                 # 16 offline pytest tests (no API calls)
├── static/index.html      # Upload UI and eval tab
├── assets/                # architecture.svg and architecture.png
├── samples/               # 30 SROIE receipts + labels.json
├── Dockerfile
├── .dockerignore
├── pyproject.toml
├── requirements.txt
└── requirements-dev.txt
```

---

## Current Limitations

- **Single-page retail receipts only:** SROIE does not have multi-page PDF invoices or complex tables across pages.
- **No explicit `tax_inclusive` field in the schema yet:** Adding `tax_inclusive: bool | None` would let Gemini read `"Incl. GST"` directly instead of relying on math checks.
- **No `currency` or row-level `qty * unit_price` check yet:** Needed before handling multi-currency B2B invoices (`USD`, `EUR`, `INR`).
- **Local storage and in-memory rate limit:** At higher traffic, `output/` and `_rate_buckets` would move to S3, Postgres, Redis, and a background job queue.

---

## Run Locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
# Add GEMINI_API_KEY and GEMINI_MODEL=gemini-3.5-flash-lite in .env

pytest -v
python scripts/eval.py
python scripts/review.py
uvicorn app.api:app --reload
```

## Run with Docker

```bash
docker build -t doc-extractor .
docker run -p 8000:8000 --env-file .env doc-extractor
```
