import json
import sys
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app.config import LABELS_PATH, SAMPLES_DIR

REPO = "ryanznie/SROIE_2019_with_labels"
SPLIT = "train"
COUNT = 30


def fetch_json(url: str):
    with urllib.request.urlopen(url, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_file(url: str, dest: Path):
    urllib.request.urlretrieve(url, dest)


def main():
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    list_url = f"https://huggingface.co/api/datasets/{REPO}/tree/main/{SPLIT}/img"
    files = fetch_json(list_url)
    jpg_files = [f["path"] for f in files if f["path"].lower().endswith((".jpg", ".jpeg", ".png"))]
    selected = jpg_files[:COUNT]

    labels = {}
    for img_rel_path in selected:
        filename = Path(img_rel_path).name
        stem = Path(img_rel_path).stem

        img_url = f"https://huggingface.co/datasets/{REPO}/resolve/main/{img_rel_path}"
        entity_url = f"https://huggingface.co/datasets/{REPO}/resolve/main/{SPLIT}/entities/{stem}.txt"

        dest_img = SAMPLES_DIR / filename
        if dest_img.exists():
            print(f"Skipping {filename} (already downloaded)")
        else:
            print(f"Downloading {filename}...")
            download_file(img_url, dest_img)

        try:
            labels[filename] = fetch_json(entity_url)
        except Exception as err:
            print(f"  Warning: could not fetch label for {stem}: {err}")

    LABELS_PATH.write_text(json.dumps(labels, indent=2), encoding="utf-8")
    print(f"\nSaved {len(selected)} receipts and {LABELS_PATH}")


if __name__ == "__main__":
    main()
