import json
import logging
import re
import time
from datetime import datetime

from google import genai
from google.genai import types
from PIL import Image

from app.checks import check_receipt
from app.config import (
    API_MAX_RETRIES,
    API_RETRY_BASE_SEC,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    LABELS_PATH,
    ROUNDING_TOLERANCE,
)
from app.schema import Receipt

logger = logging.getLogger(__name__)

# Single source of truth for the extraction prompt across CLI, API, and eval
PROMPT = (
    "Extract all structured fields from this receipt image accurately. "
    "Copy the company name and address verbatim without autocorrecting spelling."
)

# HTTP statuses worth retrying (rate limits & temporary server errors)
_TRANSIENT_MARKERS = ("429", "500", "502", "503", "504", "resource_exhausted", "unavailable", "timeout")


def get_client(api_key: str = GEMINI_API_KEY) -> genai.Client:
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing in .env")
    return genai.Client(api_key=api_key)


def _is_transient_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(marker in msg for marker in _TRANSIENT_MARKERS)


def _call_gemini_with_retry(
    client: genai.Client,
    image: Image.Image,
    model: str = GEMINI_MODEL,
    max_retries: int = API_MAX_RETRIES,
    base_delay: float = API_RETRY_BASE_SEC,
) -> str:
    """Call Gemini Structured Outputs with exponential backoff on transient failures."""
    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            response = client.models.generate_content(
                model=model,
                contents=[PROMPT, image],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=Receipt,
                ),
            )
            return response.text or ""
        except Exception as exc:
            last_exc = exc
            if attempt >= max_retries or not _is_transient_error(exc):
                raise
            delay = base_delay * (2 ** (attempt - 1))
            logger.warning(
                "Gemini transient error (attempt %d/%d): %s — retrying in %.1fs",
                attempt,
                max_retries,
                exc,
                delay,
            )
            time.sleep(delay)
    raise last_exc  # pragma: no cover


def load_ground_truth(source_name: str) -> dict | None:
    """Return SROIE ground-truth label for a sample filename, if available."""
    if not LABELS_PATH.exists():
        return None
    labels = json.loads(LABELS_PATH.read_text(encoding="utf-8"))
    return labels.get(source_name)


def run_extraction_pipeline(
    image: Image.Image,
    source_name: str,
    client: genai.Client | None = None,
    model: str = GEMINI_MODEL,
) -> dict:
    """Run the full extraction pipeline and return validated data + step trace."""
    steps = []
    t_total_start = time.perf_counter()

    # Step 1: Input metadata
    width, height = image.size
    steps.append({
        "id": "input",
        "label": "Image Loaded",
        "status": "done",
        "ms": 0,
        "detail": f"{source_name} ({width}×{height} px, mode {image.mode})",
    })

    # Step 2: Gemini VLM call with retry/backoff
    active_client = client or get_client()
    t0 = time.perf_counter()
    raw_text = _call_gemini_with_retry(active_client, image, model=model)
    vlm_ms = round((time.perf_counter() - t0) * 1000)
    steps.append({
        "id": "extract",
        "label": "Gemini VLM Extraction",
        "status": "done",
        "ms": vlm_ms,
        "detail": f"Model: {model} · returned {len(raw_text)} chars of structured JSON",
    })

    # Step 3: Pydantic schema validation (defense in depth)
    t0 = time.perf_counter()
    receipt = Receipt.model_validate_json(raw_text)
    val_ms = round((time.perf_counter() - t0) * 1000, 1)
    steps.append({
        "id": "validate",
        "label": "Pydantic Schema Validation",
        "status": "done",
        "ms": val_ms,
        "detail": f"Validated {len(receipt.line_items)} line item(s) against Receipt blueprint",
    })

    # Step 4: Deterministic math & sanity checks
    t0 = time.perf_counter()
    check = check_receipt(receipt)
    chk_ms = round((time.perf_counter() - t0) * 1000, 1)
    steps.append({
        "id": "checks",
        "label": "Deterministic Math & Sanity Checks",
        "status": check["status"].lower(),
        "ms": chk_ms,
        "detail": (
            "All checks passed cleanly"
            if not check["issues"]
            else f"{len(check['issues'])} note(s) raised (±{ROUNDING_TOLERANCE:.2f} tolerance)"
        ),
    })

    # Step 5: Routing decision
    route = "output/approved/" if check["status"] == "PASS" else "output/needs_review/"
    steps.append({
        "id": "route",
        "label": "Review Routing Decision",
        "status": "approved" if check["status"] == "PASS" else "review",
        "ms": 0,
        "detail": (
            f"Auto-approved → {route}"
            if check["status"] == "PASS"
            else f"Flagged for human review → {route}"
        ),
    })

    total_ms = round((time.perf_counter() - t_total_start) * 1000)
    logger.info(
        "Processed %s | status=%s | latency=%dms | vlm=%dms",
        source_name,
        check["status"],
        total_ms,
        vlm_ms,
    )

    return {
        "source_file": source_name,
        "model": model,
        "total_ms": total_ms,
        "status": check["status"],
        "route": route,
        "issues": check["issues"],
        "steps": steps,
        "data": receipt.model_dump(),
        "raw_json": raw_text,
        "ground_truth": load_ground_truth(source_name),
    }


def normalize_text(value: str) -> str:
    """Lowercase text and strip spaces/punctuation so minor formatting noise doesn't cause false fails."""
    return re.sub(r"[^a-z0-9]", "", value.lower())


def normalize_date(value: str) -> str:
    """Try common receipt date formats and return YYYY-MM-DD (or raw text if unparsed)."""
    text = value.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d-%m-%y", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return text


def totals_match(pred: float, truth: str, tolerance: float = 0.01) -> bool:
    """Compare numeric total against ground-truth string total."""
    return abs(pred - float(truth)) <= tolerance
