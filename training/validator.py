"""
training/validator.py
Validate and clean the processed training dataset.
Checks: flag format, code syntax, duplicates, category balance, min length.
Run: python -m training.validator
"""

import ast
import json
import hashlib
from pathlib import Path
from collections import Counter
from typing import List, Dict, Tuple

from tqdm import tqdm


PROCESSED_DIR = Path("data/processed")
EVAL_DIR = Path("data/eval")
FLAG_MIN_LEN = 5
CHALLENGE_MIN_LEN = 50
TRAIN_SPLIT = 0.8


def validate_flag(flag: str) -> bool:
    """Check if flag looks valid."""
    if not flag:
        return True  # Empty flag is acceptable (not all writeups have flags)
    return len(flag) >= FLAG_MIN_LEN and "{" in flag and "}" in flag


def validate_code(code: str) -> bool:
    """Check if Python code is syntactically valid."""
    if not code:
        return True
    try:
        ast.parse(code)
        return True
    except SyntaxError:
        return False


def validate_record(record: Dict) -> Tuple[bool, str]:
    """Validate a single training record. Returns (valid, reason)."""
    if not record.get("challenge") or len(record["challenge"]) < CHALLENGE_MIN_LEN:
        return False, "challenge too short"

    if not validate_flag(record.get("flag", "")):
        return False, "invalid flag format"

    if not validate_code(record.get("exploit_code", "")):
        return False, "invalid Python syntax in exploit_code"

    if not record.get("reasoning_trace"):
        return False, "empty reasoning trace"

    if record.get("category") not in ("pwn", "rev", "web", "crypto", "forensics", "misc"):
        return False, f"invalid category: {record.get('category')}"

    return True, ""


def deduplicate(records: List[Dict]) -> List[Dict]:
    """Remove near-duplicate records by challenge text hash."""
    seen = set()
    unique = []
    for r in records:
        key = hashlib.md5(r["challenge"][:200].encode()).hexdigest()
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


def balance_categories(records: List[Dict], max_ratio: float = 3.0) -> List[Dict]:
    """Downsample over-represented categories to max_ratio * min_count."""
    cats = Counter(r["category"] for r in records)
    if not cats:
        return records

    min_count = min(cats.values())
    max_per_cat = int(min_count * max_ratio)

    balanced = []
    cat_counts = Counter()
    for r in records:
        if cat_counts[r["category"]] < max_per_cat:
            balanced.append(r)
            cat_counts[r["category"]] += 1

    return balanced


def split_train_eval(records: List[Dict]) -> Tuple[List[Dict], List[Dict]]:
    """Split into train/eval sets, stratified by category."""
    import random
    random.seed(42)

    by_cat = {}
    for r in records:
        by_cat.setdefault(r["category"], []).append(r)

    train, eval_set = [], []
    for cat, items in by_cat.items():
        random.shuffle(items)
        split_idx = int(len(items) * TRAIN_SPLIT)
        train.extend(items[:split_idx])
        eval_set.extend(items[split_idx:])

    return train, eval_set


def run_validator():
    """Validate, clean, and split the training dataset."""
    jsonl_path = PROCESSED_DIR / "train.jsonl"
    if not jsonl_path.exists():
        print(f"No processed data found at {jsonl_path}. Run formatter first: python -m training.formatter")
        return

    # Load records
    records = []
    with open(jsonl_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                records.append(json.loads(line))

    print(f"Loaded {len(records)} records from {jsonl_path}")

    # Validate
    valid_records = []
    issues = Counter()
    for r in tqdm(records, desc="Validating"):
        ok, reason = validate_record(r)
        if ok:
            valid_records.append(r)
        else:
            issues[reason] += 1

    print(f"\nValidation: {len(valid_records)}/{len(records)} passed")
    if issues:
        print("Issues:")
        for reason, count in issues.most_common():
            print(f"  {reason}: {count}")

    # Deduplicate
    before = len(valid_records)
    valid_records = deduplicate(valid_records)
    print(f"\nDeduplication: {before} → {len(valid_records)} ({before - len(valid_records)} removed)")

    # Balance
    before = len(valid_records)
    valid_records = balance_categories(valid_records)
    print(f"Balancing: {before} → {len(valid_records)}")

    # Split
    train, eval_set = split_train_eval(valid_records)

    # Save
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    EVAL_DIR.mkdir(parents=True, exist_ok=True)

    train_path = PROCESSED_DIR / "train_validated.jsonl"
    eval_path = EVAL_DIR / "eval.jsonl"

    with open(train_path, "w", encoding="utf-8") as f:
        for r in train:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    with open(eval_path, "w", encoding="utf-8") as f:
        for r in eval_set:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"\nFinal output:")
    print(f"  Train: {train_path} ({len(train)} records)")
    print(f"  Eval:  {eval_path} ({len(eval_set)} records)")

    # Final stats
    cats = Counter(r["category"] for r in train)
    print(f"\nTrain category distribution:")
    for cat, count in cats.most_common():
        print(f"  {cat}: {count}")


if __name__ == "__main__":
    run_validator()
