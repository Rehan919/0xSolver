"""
training/formatter.py
Convert raw scraped writeups into structured JSONL training records.
Format: {id, category, challenge, reasoning_trace, exploit_code, flag}
Run: python -m training.formatter
"""

import os
import re
import json
import hashlib
from pathlib import Path
from typing import Dict, List, Optional

from tqdm import tqdm


RAW_DIR = Path("data/raw")
OUTPUT_DIR = Path("data/processed")
FLAG_RE = re.compile(r'[A-Za-z0-9_]{2,20}\{[^}]+\}')
CODE_BLOCK_RE = re.compile(r'```(?:python|py)?\s*\n(.*?)```', re.DOTALL)
INLINE_CODE_RE = re.compile(r'`([^`]{10,})`')


def extract_metadata(content: str) -> Dict:
    """Extract metadata from HTML comment at top of scraped file."""
    match = re.match(r'<!--\s*(\{.*?\})\s*-->', content)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass
    return {}


def extract_flag(text: str) -> Optional[str]:
    """Find flag pattern in text."""
    match = FLAG_RE.search(text)
    return match.group(0) if match else None


def extract_code_blocks(text: str) -> List[str]:
    """Extract Python code blocks from markdown."""
    blocks = CODE_BLOCK_RE.findall(text)
    return [b.strip() for b in blocks if len(b.strip()) > 20]


def split_sections(text: str) -> Dict[str, str]:
    """Split markdown into sections by headers."""
    sections = {}
    current_header = "intro"
    current_content = []

    for line in text.split("\n"):
        if re.match(r'^#{1,3}\s+', line):
            sections[current_header] = "\n".join(current_content).strip()
            current_header = re.sub(r'^#+\s*', '', line).strip().lower()
            current_content = []
        else:
            current_content.append(line)

    sections[current_header] = "\n".join(current_content).strip()
    return sections


def build_reasoning_trace(sections: Dict[str, str], code_blocks: List[str]) -> List[Dict]:
    """Reconstruct a reasoning trace from writeup sections."""
    trace = []

    # Challenge description → first thought
    intro = sections.get("intro", "") or sections.get("challenge", "") or sections.get("description", "")
    if intro:
        trace.append({"thought": f"Analyzing the challenge: {intro[:500]}"})

    # Analysis sections → thoughts + actions
    analysis_keys = ["analysis", "approach", "solution", "exploit", "solve", "walkthrough"]
    for key in analysis_keys:
        if key in sections and sections[key]:
            content = sections[key][:1000]
            trace.append({"thought": content})

    # Code blocks → actions
    for code in code_blocks[:3]:
        trace.append({"action": "execute_python", "input": {"code": code}})

    return trace


def format_record(filepath: Path) -> Optional[Dict]:
    """Convert a single raw writeup file into a training record."""
    content = filepath.read_text(encoding="utf-8", errors="replace")
    metadata = extract_metadata(content)

    # Strip metadata comment
    body = re.sub(r'^<!--.*?-->\s*', '', content, flags=re.DOTALL).strip()
    if len(body) < 100:
        return None

    flag = extract_flag(body)
    code_blocks = extract_code_blocks(body)
    sections = split_sections(body)

    # Determine category
    category = metadata.get("category", "misc")

    # Build challenge description (first section or first 500 chars)
    challenge = sections.get("intro", "") or sections.get("challenge", "") or body[:500]
    challenge = challenge[:1000].strip()
    if not challenge:
        return None

    # Build reasoning trace
    trace = build_reasoning_trace(sections, code_blocks)

    record_id = hashlib.md5(body.encode()).hexdigest()[:16]

    return {
        "id": f"ctf_{record_id}",
        "source": metadata.get("source", filepath.stem),
        "category": category,
        "challenge": challenge,
        "reasoning_trace": trace,
        "exploit_code": code_blocks[0] if code_blocks else "",
        "flag": flag or "",
    }


def format_to_chat(record: Dict) -> str:
    """Convert a training record to chat-format text for SFT training."""
    trace_text = ""
    for step in record["reasoning_trace"]:
        if "thought" in step:
            trace_text += f"THOUGHT: {step['thought']}\n"
        if "action" in step:
            trace_text += f"ACTION: {step['action']}\nACTION_INPUT: {json.dumps(step.get('input', {}))}\n"

    if record["flag"]:
        trace_text += f"FINAL_ANSWER: {record['flag']}\n"

    return f"<|user|>\nCTF Challenge ({record['category']}):\n{record['challenge']}\n<|assistant|>\n{trace_text}"


def run_formatter():
    """Process all raw writeups into training JSONL."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    raw_files = list(RAW_DIR.glob("*.md")) + list(RAW_DIR.glob("*.txt"))
    if not raw_files:
        print(f"No raw files found in {RAW_DIR}/. Run scraper first: python -m training.scraper")
        return

    print(f"Processing {len(raw_files)} raw writeups...")

    records = []
    for filepath in tqdm(raw_files, desc="Formatting"):
        record = format_record(filepath)
        if record:
            records.append(record)

    # Write JSONL
    jsonl_path = OUTPUT_DIR / "train.jsonl"
    with open(jsonl_path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # Write chat-format text for SFT
    chat_path = OUTPUT_DIR / "train_chat.jsonl"
    with open(chat_path, "w", encoding="utf-8") as f:
        for r in records:
            text = format_to_chat(r)
            f.write(json.dumps({"text": text}, ensure_ascii=False) + "\n")

    print(f"\nFormatted {len(records)}/{len(raw_files)} records")
    print(f"  Structured: {jsonl_path}")
    print(f"  Chat format: {chat_path}")

    # Category distribution
    from collections import Counter
    cats = Counter(r["category"] for r in records)
    print(f"\nCategory distribution:")
    for cat, count in cats.most_common():
        print(f"  {cat}: {count}")


if __name__ == "__main__":
    run_formatter()
