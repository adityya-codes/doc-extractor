import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from PIL import Image

from app.config import EVAL_RESULTS_PATH, GEMINI_MODEL, LABELS_PATH, SAMPLES_DIR
from app.extractor import (
    get_client,
    normalize_date,
    normalize_text,
    run_extraction_pipeline,
    totals_match,
)


def main():
    labels = json.loads(LABELS_PATH.read_text(encoding="utf-8"))
    client = get_client()

    fields = ["company", "date", "address", "total"]
    correct = {field: 0 for field in fields}
    check_counts = {"PASS": 0, "WARN": 0, "FAIL": 0}
    total_docs = len(labels)
    detailed_results = []

    print(f"Running evaluation on {total_docs} receipts using model: {GEMINI_MODEL}\n")

    for filename, truth in labels.items():
        image_path = SAMPLES_DIR / filename
        image = Image.open(image_path)

        result = run_extraction_pipeline(image, filename, client=client, model=GEMINI_MODEL)
        pred = result["data"]
        check = {"status": result["status"], "issues": result["issues"]}
        check_counts[check["status"]] += 1

        matches = {
            "company": normalize_text(pred["company"]) == normalize_text(truth["company"]),
            "date": normalize_date(pred["date"]) == normalize_date(truth["date"]),
            "address": normalize_text(pred["address"]) == normalize_text(truth["address"]),
            "total": totals_match(pred["total"], truth["total"]),
        }

        for field, is_match in matches.items():
            if is_match:
                correct[field] += 1

        print(f"--- {filename} | Check: {check['status']} | {result['total_ms']} ms ---")
        for field in fields:
            mark = "OK" if matches[field] else "MISS"
            print(f"  [{mark}] {field}: pred={pred[field]!r} | truth={truth[field]!r}")
        for issue in check["issues"]:
            print(f"    -> {issue}")
        print()

        detailed_results.append({
            "file": filename,
            "latency_ms": result["total_ms"],
            "matches": matches,
            "check": check,
            "predicted": pred,
            "truth": truth,
        })

    print("=== FIELD-BY-FIELD ACCURACY ===")
    for field in fields:
        score = correct[field]
        pct = round((score / total_docs) * 100, 1)
        print(f"  {field:10s}: {score}/{total_docs} ({pct}%)")

    print("\n=== MATH CHECK SUMMARY ===")
    for status, count in check_counts.items():
        print(f"  {status:6s}: {count}/{total_docs}")

    EVAL_RESULTS_PATH.write_text(json.dumps(detailed_results, indent=2), encoding="utf-8")
    print(f"\nSaved full results to {EVAL_RESULTS_PATH}")


if __name__ == "__main__":
    main()
