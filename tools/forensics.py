"""
tools/forensics.py
Forensics and steganography tools: PCAP analysis, steghide, binwalk, metadata extraction.
"""

import os
import re
import subprocess
from tools.base import BaseTool, ToolResult, run_subprocess


class PcapAnalyzer(BaseTool):
    name = "pcap_analyze"
    description = "Analyze a PCAP/PCAPNG file: list protocols, extract HTTP objects, find strings/credentials."
    args_schema = {
        "file": "Path to PCAP file",
        "filter": "BPF filter expression (e.g., 'http.request.uri', 'tcp.port == 80')",
        "action": "Action: protocols, streams, extract, strings (default: protocols)",
    }
    timeout = 60

    def _run(self, file: str, filter: str = None, action: str = "protocols", **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        if action == "protocols":
            r = run_subprocess(["tshark", "-r", file, "-q", "-z", "io,phs"], timeout=self.timeout)
            if not r.success:
                r = run_subprocess(["tcpdump", "-r", file, "--help"], timeout=5)
                if r.success:
                    return ToolResult(False, "", "tshark/tcpdump not found. Install Wireshark.")
                return ToolResult(False, "", f"Analysis failed: {r.error}")
            return ToolResult(True, r.output[:6000])

        elif action == "streams":
            r = run_subprocess(["tshark", "-r", file, "-q", "-z", "follow,tcp,raw,0"], timeout=self.timeout)
            return ToolResult(r.success, r.output[:6000])

        elif action == "strings":
            r = run_subprocess(["strings", "-n", "6", file], timeout=30)
            interesting = [
                l for l in r.output.split("\n")
                if any(kw in l.lower() for kw in ["password", "pass", "flag", "ctf", "login", "admin", "token", "secret", "key", "auth"])
            ]
            return ToolResult(True, "\n".join(interesting[:100]))

        elif action == "extract":
            r = run_subprocess(["tshark", "-r", file, "-q", "--export-objects", "http,tmp_httpextract"], timeout=self.timeout)
            return ToolResult(r.success, f"Extracted to tmp_httpextract/\n{r.output[:1000]}")

        return ToolResult(False, "", f"Unknown action: {action}")


class Steghide(BaseTool):
    name = "steghide"
    description = "Extract hidden data from images/audio using steghide."
    args_schema = {
        "file": "Path to stego file (JPEG, WAV, AU)",
        "password": "Password (try empty first, then rockyou)",
        "extract": "Extract file content to stdout (default: true)",
    }
    timeout = 30

    def _run(self, file: str, password: str = "", extract: bool = True, **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        args = ["steghide", "extract", "-sf", file, "-xf", "-", "-p", password or ""]
        r = run_subprocess(args, timeout=self.timeout)
        if not r.success:
            return ToolResult(False, "", f"steghide failed: {r.error}")
        return ToolResult(True, r.output[:8000])


class BinwalkExtract(BaseTool):
    name = "binwalk_extract"
    description = "Scan a file for embedded data/signatures and optionally auto-extract."
    args_schema = {
        "file": "Path to file",
        "extract": "Auto-extract embedded files (default: true)",
        "signature": "Show file signatures (default: true)",
    }
    timeout = 60

    def _run(self, file: str, extract: bool = True, signature: bool = True, **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        args = ["binwalk", file]
        if signature:
            args.append("-B")
        if extract:
            args.append("-e")

        r = run_subprocess(args, timeout=self.timeout)
        if not r.success:
            return ToolResult(False, "", f"binwalk failed: {r.error}")
        return ToolResult(True, r.output[:6000])


class MetadataExtract(BaseTool):
    name = "metadata_extract"
    description = "Extract EXIF/metadata from images, documents, archives using exiftool."
    args_schema = {"file": "Path to file"}
    timeout = 15

    def _run(self, file: str, **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        r = run_subprocess(["exiftool", "-a", "-G", "-g", "1", file], timeout=self.timeout)
        return ToolResult(r.success, r.output[:8000])


class ForemostExtract(BaseTool):
    name = "foremost_extract"
    description = "Carve files from binary data using foremost (supports JPEG, PNG, GIF, AVI, etc)."
    args_schema = {"file": "Path to file", "output_dir": "Output directory (default: /tmp/foremost_out)"}
    timeout = 60

    def _run(self, file: str, output_dir: str = "/tmp/foremost_out", **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        os.makedirs(output_dir, exist_ok=True)
        r = run_subprocess(["foremost", "-o", output_dir, "-i", file], timeout=self.timeout)
        if not r.success:
            return ToolResult(False, "", f"foremost failed: {r.error}")

        carved = os.listdir(output_dir) if os.path.exists(output_dir) else []
        return ToolResult(True, f"Extracted to {output_dir}/\nFiles: {carved}")


class ZipCrack(BaseTool):
    name = "zip_crack"
    description = "Bruteforce a password-protected ZIP file using a wordlist."
    args_schema = {"file": "Path to ZIP file", "wordlist": "Path to wordlist file (default: rockyou.txt path)"}
    timeout = 120

    def _run(self, file: str, wordlist: str = None, **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        if not wordlist:
            wordlist_paths = ["/usr/share/wordlists/rockyou.txt", "/usr/share/wordlists/rockyou.txt.gz"]
            for wp in wordlist_paths:
                if os.path.exists(wp):
                    wordlist = wp
                    break
            if not wordlist:
                return ToolResult(False, "", "No wordlist found. Install rockyou.txt or provide --wordlist path")

        r = run_subprocess(["fcrackzip", "-u", "-D", "-p", wordlist, file], timeout=self.timeout)
        if not r.success:
            return ToolResult(False, "", f"fcrackzip failed: {r.error}")
        return ToolResult(True, r.output)


class ImageLSB(BaseTool):
    name = "image_lsb"
    description = "Extract LSB (Least Significant Bit) steganography from an image. Checks R/G/B/A channels."
    args_schema = {
        "file": "Path to image file (PNG/BMP preferred)",
        "channel": "Color channel: r, g, b, a, or all (default: all)",
        "bits": "Number of LSBs to extract: 1-4 (default: 1)",
    }
    timeout = 30

    def _run(self, file: str, channel: str = "all", bits: int = 1, **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        try:
            from PIL import Image
        except ImportError:
            return ToolResult(False, "", "Pillow not installed: pip install Pillow")

        img = Image.open(file)
        pixels = img.load()
        w, h = img.size
        results = []

        channels = {"r": 0, "g": 1, "b": 2, "a": 3}
        if channel == "all":
            check = ["r", "g", "b"]
        else:
            check = [channel.lower()]

        mask = (1 << int(bits)) - 1

        for ch_name in check:
            ch_idx = channels[ch_name]
            extracted_bits = []
            for y in range(h):
                for x in range(w):
                    px = pixels[x, y]
                    if isinstance(px, int):
                        val = px
                    elif ch_idx < len(px):
                        val = px[ch_idx]
                    else:
                        continue
                    extracted_bits.append(val & mask)

            # Convert bits to bytes
            byte_data = bytearray()
            for i in range(0, len(extracted_bits) - 7, 8 // int(bits)):
                byte_val = 0
                for j in range(8 // int(bits)):
                    if i + j < len(extracted_bits):
                        byte_val = (byte_val << int(bits)) | extracted_bits[i + j]
                byte_data.append(byte_val & 0xFF)
                if len(byte_data) > 2000:
                    break

            # Check for readable content
            text = bytes(byte_data).decode("ascii", errors="replace")
            printable = sum(1 for c in text[:500] if 32 <= ord(c) < 127)
            ratio = printable / min(len(text), 500) if text else 0

            preview = text[:300] if ratio > 0.6 else bytes(byte_data[:100]).hex()
            results.append(f"[Channel {ch_name.upper()}, {bits} LSB] printable={ratio:.0%}\n  {preview}")

        return ToolResult(True, "\n\n".join(results))