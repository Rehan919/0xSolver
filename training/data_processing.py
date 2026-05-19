"""
training/data_processing.py
Collect, clean, and format CTF challenge-solution pairs for training.
Run: python -m training.data_processing
"""

import os
import json
import yaml
import requests
from pathlib import Path
from datasets import load_dataset


def collect_from_ctfdae():
    """Download CTF challenge data from public CTF writeup datasets."""
    output_dir = Path("data/raw")
    output_dir.mkdir(exist_ok=True)

    sources = [
        ("https://huggingface.co/datasets/Nautilus/ctf-challenges/resolve/main/data/train.jsonl", "ctfdae.jsonl"),
    ]

    for url, fname in sources:
        out_path = output_dir / fname
        if out_path.exists():
            print(f"Already exists: {out_path}")
            continue
        try:
            r = requests.get(url, stream=True, timeout=30)
            r.raise_for_status()
            out_path.write_bytes(r.content)
            print(f"Downloaded: {out_path} ({out_path.stat().st_size / 1024 / 1024:.1f}MB)")
        except Exception as e:
            print(f"Failed to download {url}: {e}")


def process_jsonl(jsonl_path: str, output_dir: str):
    """Convert JSONL CTF data to plain text format."""
    output_dir = Path(output_dir)
    output_dir.mkdir(exist_ok=True)

    with open(jsonl_path, "r", errors="replace") as f:
        for i, line in enumerate(f):
            try:
                item = json.loads(line)
                challenge = item.get("description", item.get("problem", ""))
                solution = item.get("writeup", item.get("solution", ""))
                flag = item.get("flag", "")

                if challenge and solution:
                    text = f"{challenge}\n---\n{solution}"
                    (output_dir / f"sample_{i:04d}.txt").write_text(text)
            except json.JSONDecodeError:
                continue

    print(f"Processed {i+1} examples to {output_dir}")


def deduplicate(data_dir: str):
    """Remove near-duplicate challenge descriptions."""
    import hashlib

    seen = set()
    removed = 0

    for path in Path(data_dir).glob("*.txt"):
        content = path.read_text(errors="replace")
        key = hashlib.sha256(content.encode()).hexdigest()
        if key in seen:
            path.unlink()
            removed += 1
        else:
            seen.add(key)

    print(f"Removed {removed} duplicates")


if __name__ == "__main__":
    cfg = yaml.safe_load(open("config.yaml", "r"))
    raw_dir = cfg["training"]["raw_data_dir"]

    collect_from_ctfdae()
    for jsonl in Path(raw_dir).glob("*.jsonl"):
        process_jsonl(str(jsonl), raw_dir)

    print("Data processing complete.")
    print(f"Raw examples: {len(list(Path(raw_dir).glob('*.txt')))}")