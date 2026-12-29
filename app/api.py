import io
import json
import logging
import time
from collections import defaultdict
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import ValidationError

from app.config import (
    EVAL_RESULTS_PATH,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    LABELS_PATH,
    MAX_UPLOAD_BYTES,
    RATE_LIMIT_PER_MIN,
    SAMPLES_DIR,
    STATIC_DIR,
    configure_logging,
)
from app.extractor import run_extraction_pipeline

configure_logging()
logger = logging.getLogger(__name__)

# In-memory sliding-window timestamps per client IP (protects API key on public demos)
_rate_buckets: dict[str, list[float]] = defaultdict(list)

app = FastAPI(title="Receipt & Invoice Extractor")

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def _enforce_rate_limit(request: Request) -> None:
    """Allow at most RATE_LIMIT_PER_MIN extraction calls per minute per IP."""
    forwarded = request.headers.get("x-forwarded-for")
    client_ip = forwarded.split(",")[0].strip() if forwarded else (
        request.client.host if request.client else "unknown"
    )
    now = time.monotonic()
    recent = [ts for ts in _rate_buckets[client_ip] if now - ts < 60.0]
    if len(recent) >= RATE_LIMIT_PER_MIN:
        _rate_buckets[client_ip] = recent
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded ({RATE_LIMIT_PER_MIN}/min). Please wait a moment.",
        )
    recent.append(now)
    _rate_buckets[client_ip] = recent


def _safe_sample_path(filename: str) -> Path:
    """Block path traversal attempts like ../../.env."""
    safe_name = Path(filename).name
    path = SAMPLES_DIR / safe_name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Sample not found")
    return path


def _execute_safely(image: Image.Image, source_name: str) -> dict:
    try:
        return run_extraction_pipeline(image, source_name)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    except ValidationError as exc:
        logger.error("Schema validation failed for %s: %s", source_name, exc)
        raise HTTPException(status_code=422, detail=f"Schema validation failed: {exc}")
    except Exception as exc:
        logger.exception("Extraction failed for %s", source_name)
        raise HTTPException(status_code=502, detail=f"Extraction provider error: {exc}")


@app.get("/")
def serve_home():
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="static/index.html not found")
    return FileResponse(index_path)


@app.get("/api/health")
def health():
    return {"ok": True, "model": GEMINI_MODEL, "api_key_set": bool(GEMINI_API_KEY)}


@app.get("/api/samples")
def list_samples():
    if not SAMPLES_DIR.exists():
        return {"count": 0, "samples": []}
    labels = {}
    if LABELS_PATH.exists():
        labels = json.loads(LABELS_PATH.read_text(encoding="utf-8"))
    files = sorted(
        p.name
        for p in SAMPLES_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
    )
    items = [
        {
            "filename": name,
            "company": labels.get(name, {}).get("company", ""),
            "total": labels.get(name, {}).get("total", ""),
            "date": labels.get(name, {}).get("date", ""),
        }
        for name in files
    ]
    return {"count": len(items), "samples": items}


@app.get("/api/samples/{filename}")
def get_sample_image(filename: str):
    return FileResponse(_safe_sample_path(filename))


@app.post("/api/extract")
async def extract_uploaded(request: Request, file: UploadFile = File(...)):
    _enforce_rate_limit(request)
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        mb = round(MAX_UPLOAD_BYTES / (1024 * 1024), 1)
        raise HTTPException(status_code=413, detail=f"Image too large (max {mb} MB).")
    try:
        image = Image.open(io.BytesIO(content))
        image.load()
    except Exception:
        raise HTTPException(status_code=400, detail="File is not a valid image.")
    return _execute_safely(image, file.filename or "upload.jpg")


@app.post("/api/extract-sample/{filename}")
def extract_sample(filename: str, request: Request):
    _enforce_rate_limit(request)
    path = _safe_sample_path(filename)
    image = Image.open(path)
    return _execute_safely(image, path.name)


@app.get("/api/eval")
def get_eval():
    if not EVAL_RESULTS_PATH.exists():
        return {
            "available": False,
            "message": "Run `python scripts/eval.py` first to generate eval_results.json.",
        }
    results = json.loads(EVAL_RESULTS_PATH.read_text(encoding="utf-8"))
    total_docs = len(results)
    fields = ["company", "date", "address", "total"]
    accuracy = {}
    for field in fields:
        hits = sum(1 for r in results if r["matches"].get(field))
        accuracy[field] = {
            "hits": hits,
            "total": total_docs,
            "pct": round((hits / total_docs) * 100, 1) if total_docs else 0.0,
        }
    checks = {"PASS": 0, "WARN": 0, "FAIL": 0}
    for r in results:
        st = r["check"]["status"]
        checks[st] = checks.get(st, 0) + 1
    return {
        "available": True,
        "count": total_docs,
        "model": GEMINI_MODEL,
        "accuracy": accuracy,
        "checks": checks,
        "results": results,
    }
