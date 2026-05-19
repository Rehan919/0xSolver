"""
training/eval.py
Evaluate the CTF solver agent on a held-out test set.
Run: python -m training.eval
"""

import json
import os
import yaml
from pathlib import Path
from agent.agent import CTFAgent
from agent.parser import FlagExtractor


def load_test_set(eval_dir: str):
    examples = []
    for fname in Path(eval_dir).glob("*.txt"):
        content = fname.read_text(errors="replace")
        parts = content.split("\n---\n", 1)
        if len(parts) == 2:
            challenge, solution = parts
            for flag in FlagExtractor.extract_all(solution):
                examples.append({
                    "challenge": challenge.strip(),
                    "expected": flag,
                })
    return examples


def evaluate():
    cfg = yaml.safe_load(open("config.yaml", "r"))
    eval_dir = cfg["training"]["eval_dir"]

    if not os.path.exists(eval_dir):
        print(f"Eval directory not found: {eval_dir}")
        print("Create data/eval/*.txt files with format:\n<challenge>\n---\n...flag{...}...")
        return

    examples = load_test_set(eval_dir)
    if not examples:
        print("No valid test examples found.")
        return

    print(f"Evaluating {len(examples)} test cases...")

    agent = CTFAgent(config_path="config.yaml", verbose=False)
    results = []

    for i, ex in enumerate(examples):
        print(f"\n[{i+1}/{len(examples)}] Running: {ex['challenge'][:60]}...")
        result = agent.solve(challenge=ex["challenge"])

        found = FlagExtractor.extract(result.get("flag", "") or "")
        correct = found == ex["expected"]

        results.append({
            "challenge": ex["challenge"][:100],
            "expected": ex["expected"],
            "found": found,
            "correct": correct,
            "iterations": result.get("iterations", 0),
            "error": result.get("error"),
        })

        status = "PASS" if correct else "FAIL"
        print(f"  Expected: {ex['expected']}")
        print(f"  Found: {found or '(none)'} → {status}")

    correct_count = sum(1 for r in results if r["correct"])
    print(f"\n{'='*50}")
    print(f"Results: {correct_count}/{len(results)} correct ({100*correct_count/len(results):.1f}%)")

    for r in results:
        mark = "OK" if r["correct"] else "XX"
        print(f"  [{mark}] {r['challenge'][:60]} | got: {r['found']}")


if __name__ == "__main__":
    evaluate()