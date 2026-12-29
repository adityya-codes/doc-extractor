import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app.config import APPROVED_DIR, EVAL_RESULTS_PATH, REVIEW_DIR


def route_receipts():
    """Sort extracted receipts into output/approved/ vs output/needs_review/."""
    APPROVED_DIR.mkdir(parents=True, exist_ok=True)
    REVIEW_DIR.mkdir(parents=True, exist_ok=True)

    # Clear stale outputs from previous runs so counts stay accurate
    for folder in (APPROVED_DIR, REVIEW_DIR):
        for old_file in folder.glob("*.json"):
            old_file.unlink()

    results = json.loads(EVAL_RESULTS_PATH.read_text(encoding="utf-8"))
    approved_count = 0
    review_count = 0

    for entry in results:
        filename = Path(entry["file"]).stem + ".json"
        status = entry["check"]["status"]
        issues = entry["check"]["issues"]

        payload = {
            "source_file": entry["file"],
            "status": status,
            "review_reasons": issues,
            "data": entry["predicted"],
        }

        if status == "PASS":
            dest = APPROVED_DIR / filename
            approved_count += 1
        else:
            dest = REVIEW_DIR / filename
            review_count += 1

        dest.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"[{status:4s}] {entry['file']} -> {dest}")

    print("\n=== REVIEW QUEUE SUMMARY ===")
    print(f"  Approved (auto-ready): {approved_count}")
    print(f"  Needs human review   : {review_count}")


if __name__ == "__main__":
    route_receipts()
