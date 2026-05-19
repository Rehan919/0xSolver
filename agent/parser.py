"""
agent/parser.py
Parses the LLM's ReAct output into structured actions.
Also handles flag extraction from any text.
"""

import re
import json
from dataclasses import dataclass
from typing import Optional, Tuple


# ─── Flag Patterns ─────────────────────────────────────────────────────────────
FLAG_PATTERNS = [
    r'(flag\{[^}]+\})',
    r'(ctf\{[^}]+\})',
    r'(picoctf\{[^}]+\})',
    r'(htb\{[^}]+\})',
    r'(ductf\{[^}]+\})',
    r'(rctf\{[^}]+\})',
    r'(tctf\{[^}]+\})',
    r'(nactf\{[^}]+\})',
    r'(bsides\{[^}]+\})',
    r'([A-Z]{2,10}\{[A-Za-z0-9_\-!@#$%^&*()+=.,? ]+\})',
]

_FLAG_RE = re.compile('|'.join(FLAG_PATTERNS), re.IGNORECASE)


@dataclass
class AgentStep:
    thought: str
    action: Optional[str] = None
    action_input: Optional[dict] = None
    final_answer: Optional[str] = None
    raw: str = ""
    parse_error: Optional[str] = None


class ReActParser:
    """
    Parses the LLM's raw text output into a structured AgentStep.
    Handles messy/incomplete LLM outputs gracefully.
    """

    def parse(self, text: str) -> AgentStep:
        raw = text.strip()

        # ── Check for FINAL_ANSWER ─────────────────────────────────────────────
        final_match = re.search(
            r'FINAL_ANSWER\s*:\s*(.+?)(?:\n|$)', text, re.IGNORECASE | re.DOTALL
        )
        if final_match:
            answer = final_match.group(1).strip()
            thought = self._extract_thought(text)
            return AgentStep(thought=thought, final_answer=answer, raw=raw)

        # ── Extract THOUGHT ────────────────────────────────────────────────────
        thought = self._extract_thought(text)

        # ── Extract ACTION ─────────────────────────────────────────────────────
        action_match = re.search(r'ACTION\s*:\s*([a-zA-Z_][a-zA-Z0-9_]*)', text, re.IGNORECASE)
        if not action_match:
            # LLM might have deviated from format — try to detect embedded flag
            flag = FlagExtractor.extract(text)
            if flag:
                return AgentStep(thought=thought, final_answer=flag, raw=raw)
            return AgentStep(
                thought=thought,
                raw=raw,
                parse_error="No ACTION found in LLM output. LLM may have deviated from format."
            )

        action = action_match.group(1).strip()

        # ── Extract ACTION_INPUT ───────────────────────────────────────────────
        input_match = re.search(
            r'ACTION_INPUT\s*:\s*(\{.*?\})',
            text,
            re.IGNORECASE | re.DOTALL
        )
        action_input = {}
        if input_match:
            try:
                raw_json = input_match.group(1).strip()
                # Fix common LLM JSON errors
                raw_json = self._sanitize_json(raw_json)
                action_input = json.loads(raw_json)
            except json.JSONDecodeError as exc:
                return AgentStep(
                    thought=thought,
                    action=action,
                    raw=raw,
                    parse_error=f"Invalid JSON in ACTION_INPUT: {exc}"
                )

        return AgentStep(
            thought=thought,
            action=action,
            action_input=action_input,
            raw=raw
        )

    def _extract_thought(self, text: str) -> str:
        match = re.search(
            r'THOUGHT\s*:\s*(.*?)(?=ACTION\s*:|FINAL_ANSWER\s*:|$)',
            text,
            re.IGNORECASE | re.DOTALL
        )
        if match:
            return match.group(1).strip()
        return text.strip()[:500]

    def _sanitize_json(self, raw: str) -> str:
        """Fix common LLM JSON mistakes."""
        # Remove trailing commas before closing brace/bracket
        raw = re.sub(r',\s*([}\]])', r'\1', raw)
        # Replace smart quotes
        raw = raw.replace('\u201c', '"').replace('\u201d', '"')
        raw = raw.replace('\u2018', "'").replace('\u2019', "'")
        return raw


class FlagExtractor:
    """Extract CTF flags from any text blob."""

    @staticmethod
    def extract(text: str) -> Optional[str]:
        """Return the first flag found in text, or None."""
        match = _FLAG_RE.search(text)
        if match:
            # Return the first non-None group
            for group in match.groups():
                if group:
                    return group.strip()
        return None

    @staticmethod
    def extract_all(text: str) -> list:
        """Return all flags found in text."""
        flags = []
        for match in _FLAG_RE.finditer(text):
            for group in match.groups():
                if group and group not in flags:
                    flags.append(group.strip())
        return flags

    @staticmethod
    def looks_like_flag(text: str) -> bool:
        return bool(_FLAG_RE.search(text))
