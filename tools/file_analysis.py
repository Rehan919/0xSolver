"""
tools/file_analysis.py
Universal file triage — first tool the agent should call for any file.
Provides: magic bytes, entropy, strings, hex dump, file type.
"""

import os
import math
import subprocess
import struct
from pathlib import Path
from tools.base import BaseTool, ToolResult, run_subprocess


class AutoTriage(BaseTool):
    name = "auto_triage"
    description = (
        "Perform full triage of a challenge file. Returns: file type, architecture, "
        "entropy, magic bytes, printable strings (first 50), and hex dump of first 64 bytes. "
        "Always call this FIRST when given a file."
    )
    args_schema = {"file": "Path to the file to analyze"}
    timeout = 30

    def _run(self, file: str, **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        report = []
        report.append(f"=== TRIAGE: {file} ===\n")

        # File size
        size = os.path.getsize(file)
        report.append(f"Size: {size} bytes ({size/1024:.1f} KB)")

        # Magic bytes + file type
        try:
            with open(file, "rb") as f:
                header = f.read(16)
            report.append(f"Magic bytes (hex): {header.hex()}")
            report.append(f"File type: {_identify_magic(header)}")
        except Exception as e:
            report.append(f"Magic bytes: error ({e})")

        # Entropy
        entropy = _calc_entropy(file)
        report.append(f"Entropy: {entropy:.2f}/8.0 ({'high = encrypted/packed' if entropy > 7.0 else 'normal'})")

        # `file` command (if available)
        r = run_subprocess(["file", file], timeout=5)
        if r.success:
            report.append(f"file(1): {r.output.strip()}")

        # Strings — first 50 printable strings >= 4 chars
        strings = _extract_strings(file, min_len=4, max_count=50)
        report.append(f"\nPrintable strings ({len(strings)} shown):")
        report.append("\n".join(f"  {s}" for s in strings))

        # Hex dump first 64 bytes
        report.append("\nHex dump (first 64 bytes):")
        report.append(_hex_dump(file, length=64))

        return ToolResult(True, "\n".join(report))


class FileInfo(BaseTool):
    name = "file_info"
    description = "Get quick file metadata: type, size, EXIF data (for images), and magic bytes."
    args_schema = {"file": "Path to the file"}
    timeout = 15

    def _run(self, file: str, **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        lines = []
        lines.append(f"File: {file}")
        lines.append(f"Size: {os.path.getsize(file)} bytes")

        r = run_subprocess(["file", file], timeout=5)
        if r.success:
            lines.append(f"Type: {r.output.strip()}")

        # EXIF via exiftool
        r2 = run_subprocess(["exiftool", file], timeout=10)
        if r2.success:
            lines.append("\nEXIF/Metadata:")
            lines.append(r2.output[:3000])

        return ToolResult(True, "\n".join(lines))


class HexDump(BaseTool):
    name = "hex_dump"
    description = "Show hex dump of a file section."
    args_schema = {
        "file": "Path to file",
        "offset": "Byte offset to start (default 0)",
        "length": "Number of bytes to show (default 256)",
    }
    timeout = 10

    def _run(self, file: str, offset: int = 0, length: int = 256, **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")
        try:
            with open(file, "rb") as f:
                f.seek(offset)
                data = f.read(length)
            return ToolResult(True, _hex_dump_bytes(data, offset))
        except Exception as e:
            return ToolResult(False, "", str(e))


class EntropyCheck(BaseTool):
    name = "entropy_check"
    description = "Calculate the entropy of a file (0-8). High entropy (>7.5) indicates encryption or compression."
    args_schema = {"file": "Path to file"}
    timeout = 10

    def _run(self, file: str, **kwargs) -> ToolResult:
        e = _calc_entropy(file)
        interpretation = (
            "Likely encrypted or compressed (try unzip, decrypt)"
            if e > 7.5
            else "Normal binary/text content" if e > 3.0
            else "Mostly zeros or sparse data"
        )
        return ToolResult(True, f"Entropy: {e:.4f}/8.0 — {interpretation}")


# ── Helpers ───────────────────────────────────────────────────────────────────

def _calc_entropy(path: str) -> float:
    try:
        with open(path, "rb") as f:
            data = f.read(65536)
        if not data:
            return 0.0
        freq = [0] * 256
        for byte in data:
            freq[byte] += 1
        n = len(data)
        return -sum((c/n) * math.log2(c/n) for c in freq if c)
    except Exception:
        return 0.0


def _extract_strings(path: str, min_len: int = 4, max_count: int = 50) -> list:
    strings = []
    current = []
    try:
        with open(path, "rb") as f:
            data = f.read()
        for byte in data:
            c = chr(byte)
            if 32 <= byte < 127:
                current.append(c)
            else:
                if len(current) >= min_len:
                    strings.append("".join(current))
                    if len(strings) >= max_count:
                        break
                current = []
    except Exception:
        pass
    return strings


def _hex_dump(path: str, length: int = 64) -> str:
    try:
        with open(path, "rb") as f:
            data = f.read(length)
        return _hex_dump_bytes(data, 0)
    except Exception:
        return "(error reading file)"


def _hex_dump_bytes(data: bytes, offset: int = 0) -> str:
    lines = []
    for i in range(0, len(data), 16):
        chunk = data[i:i+16]
        hex_part = " ".join(f"{b:02x}" for b in chunk).ljust(48)
        ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{offset+i:08x}  {hex_part}  |{ascii_part}|")
    return "\n".join(lines)


def _identify_magic(header: bytes) -> str:
    magic_map = {
        b"\x7fELF": "ELF binary (Linux/Unix executable)",
        b"MZ": "PE binary (Windows executable/DLL)",
        b"\xff\xd8\xff": "JPEG image",
        b"\x89PNG": "PNG image",
        b"GIF8": "GIF image",
        b"PK\x03\x04": "ZIP archive",
        b"PK\x05\x06": "ZIP archive (empty)",
        b"\x1f\x8b": "GZIP compressed",
        b"BZh": "BZIP2 compressed",
        b"\xfd7zXZ\x00": "XZ compressed",
        b"Rar!": "RAR archive",
        b"7z\xbc\xaf": "7-Zip archive",
        b"%PDF": "PDF document",
        b"RIFF": "RIFF (WAV/AVI)",
        b"OggS": "OGG audio",
        b"ID3": "MP3 audio",
        b"\xca\xfe\xba\xbe": "Java class file",
        b"\xce\xfa\xed\xfe": "Mach-O 32-bit",
        b"\xcf\xfa\xed\xfe": "Mach-O 64-bit",
    }
    for magic, desc in magic_map.items():
        if header.startswith(magic):
            return desc
    if all(32 <= b < 127 or b in (9, 10, 13) for b in header):
        return "Plain text / ASCII"
    return "Unknown binary"
