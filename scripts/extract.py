import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from PIL import Image

from app.extractor import run_extraction_pipeline


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/extract.py <path-to-receipt-image>")
        sys.exit(1)

    image_path = Path(sys.argv[1])
    if not image_path.is_file():
        print(f"Error: file not found: {image_path}")
        sys.exit(1)

    image = Image.open(image_path)
    result = run_extraction_pipeline(image, image_path.name)

    print("--- VALIDATED RECEIPT ---")
    print(json.dumps(result["data"], indent=2))
    print(f"\n--- CHECKS ({result['total_ms']} ms) ---")
    print(f"Status: {result['status']} -> {result['route']}")
    for issue in result["issues"]:
        print(f" - {issue}")


if __name__ == "__main__":
    main()
