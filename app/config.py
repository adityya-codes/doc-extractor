import logging
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Project root (parent of app/)
ROOT_DIR = Path(__file__).resolve().parent.parent

# Data & static paths
SAMPLES_DIR = ROOT_DIR / "samples"
LABELS_PATH = SAMPLES_DIR / "labels.json"
EVAL_RESULTS_PATH = ROOT_DIR / "eval_results.json"
OUTPUT_DIR = ROOT_DIR / "output"
APPROVED_DIR = OUTPUT_DIR / "approved"
REVIEW_DIR = OUTPUT_DIR / "needs_review"
STATIC_DIR = ROOT_DIR / "static"

# Model & API configuration
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

# Reliability & business rules
ROUNDING_TOLERANCE = float(os.getenv("ROUNDING_TOLERANCE", "0.05"))
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
API_MAX_RETRIES = int(os.getenv("API_MAX_RETRIES", "3"))
API_RETRY_BASE_SEC = float(os.getenv("API_RETRY_BASE_SEC", "1.0"))
RATE_LIMIT_PER_MIN = int(os.getenv("RATE_LIMIT_PER_MIN", "10"))


def configure_logging() -> None:
    """Configure consistent structured console logging for the service."""
    level = os.getenv("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    )
