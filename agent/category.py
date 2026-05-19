"""
agent/category.py
Auto-detect CTF challenge category from files and description text.
Used when user doesn't specify --category.
"""

import math
import os
import re
from pathlib import Path
from typing import Optional


CATEGORIES = ["pwn", "rev", "web", "crypto", "forensics", "misc"]

# Magic byte signatures
MAGIC_BYTES = {
    b"\x7fELF": "pwn",               # ELF binary (Linux) → pwn or rev
    b"MZ": "rev",                    # PE binary (Windows) → rev
    b"\xce\xfa\xed\xfe": "rev",     # Mach-O 32-bit
    b"\xcf\xfa\xed\xfe": "rev",     # Mach-O 64-bit
    b"PK\x03\x04": "forensics",     # ZIP archive
    b"\xff\xd8\xff": "forensics",   # JPEG
    b"\x89PNG": "forensics",        # PNG
    b"GIF8": "forensics",           # GIF
    b"RIFF": "forensics",           # WAV/AVI
    b"ID3": "forensics",            # MP3
    b"%PDF": "forensics",           # PDF
    b"OggS": "forensics",           # OGG audio
}

# Text keywords → category
TEXT_KEYWORDS = {
    "pwn": ["overflow", "buffer", "heap", "stack", "shellcode", "exploit", "binary", "rop", "libc", "got", "plt"],
    "rev": ["reverse", "decompile", "disassemble", "keygen", "serial", "license", "crackme", "obfuscat"],
    "web": ["http", "https", "server", "flask", "django", "nodejs", "php", "sql", "xss", "cookie", "login", "api", "jwt", "endpoint"],
    "crypto": ["encrypt", "decrypt", "cipher", "rsa", "aes", "xor", "key", "ciphertext", "plaintext", "n=", "e=", "c=", "modulus", "base64", "hash"],
    "forensics": ["pcap", "wireshark", "stego", "steganography", "metadata", "image", "hidden", "extract", "forensic", "memory dump", "volatility"],
    "misc": ["puzzle", "trivia", "programming", "brainfuck", "whitespace", "esoteric", "qr", "morse", "audio", "barcode"],
}


class CategoryDetector:
    """Detect CTF category from challenge files and/or text description."""

    def detect(
        self,
        file_path: Optional[str] = None,
        description: Optional[str] = None,
        url: Optional[str] = None,
    ) -> str:
        """Return the best-guess category string."""

        scores = {cat: 0 for cat in CATEGORIES}

        # ── URL provided → web ──────────────────────────────────────────────
        if url:
            scores["web"] += 5

        # ── Analyze file ────────────────────────────────────────────────────
        if file_path and os.path.isfile(file_path):
            file_score = self._score_file(file_path)
            for cat, score in file_score.items():
                scores[cat] += score

        # ── Analyze description text ────────────────────────────────────────
        if description:
            text_score = self._score_text(description)
            for cat, score in text_score.items():
                scores[cat] += score

        # ── Pick best ───────────────────────────────────────────────────────
        best = max(scores, key=scores.get)
        if scores[best] == 0:
            return "misc"
        return best

    def _score_file(self, path: str) -> dict:
        scores = {cat: 0 for cat in CATEGORIES}

        # File extension
        ext = Path(path).suffix.lower()
        ext_map = {
            ".pcap": "forensics", ".pcapng": "forensics",
            ".png": "forensics", ".jpg": "forensics", ".jpeg": "forensics",
            ".gif": "forensics", ".bmp": "forensics", ".wav": "forensics",
            ".mp3": "forensics", ".mp4": "forensics",
            ".zip": "forensics", ".tar": "forensics", ".gz": "forensics",
            ".py": "rev", ".exe": "rev", ".dll": "rev",
            ".php": "web", ".js": "web", ".html": "web",
        }
        if ext in ext_map:
            scores[ext_map[ext]] += 3

        # Magic bytes
        try:
            with open(path, "rb") as f:
                header = f.read(16)
            for magic, cat in MAGIC_BYTES.items():
                if header.startswith(magic):
                    scores[cat] += 5
                    # ELF could be pwn or rev
                    if magic == b"\x7fELF":
                        scores["pwn"] += 3  # Give equal weight
                    break
        except Exception:
            pass

        # Entropy
        try:
            entropy = self._file_entropy(path)
            if entropy > 7.5:
                scores["crypto"] += 2   # High entropy = encrypted
                scores["forensics"] += 1
        except Exception:
            pass

        # Filename hints
        name = Path(path).stem.lower()
        for keyword in ["vuln", "pwn", "exploit", "overflow", "heap"]:
            if keyword in name:
                scores["pwn"] += 2
        for keyword in ["rev", "crackme", "keygen", "serial"]:
            if keyword in name:
                scores["rev"] += 2
        for keyword in ["crypto", "rsa", "cipher", "enc"]:
            if keyword in name:
                scores["crypto"] += 2

        return scores

    def _score_text(self, text: str) -> dict:
        text_lower = text.lower()
        scores = {cat: 0 for cat in CATEGORIES}
        for cat, keywords in TEXT_KEYWORDS.items():
            for kw in keywords:
                if kw in text_lower:
                    scores[cat] += 1
        return scores

    def _file_entropy(self, path: str) -> float:
        with open(path, "rb") as f:
            data = f.read(65536)  # First 64KB
        if not data:
            return 0.0
        freq = [0] * 256
        for byte in data:
            freq[byte] += 1
        length = len(data)
        entropy = 0.0
        for count in freq:
            if count:
                p = count / length
                entropy -= p * math.log2(p)
        return entropy
