"""
tools/crypto.py
Cryptography tools: RSA attacks, XOR, z3 solver, classical cipher analysis,
hash cracking, encoding detection.
"""

import base64
import math
import re
import string
from collections import Counter
from tools.base import BaseTool, ToolResult, run_subprocess


class RSAAttack(BaseTool):
    name = "rsa_attack"
    description = (
        "Attempt common RSA attacks given N, e, ciphertext c. "
        "Tries: small e (cube/eth root), Wiener's attack, FactorDB lookup."
    )
    args_schema = {
        "n": "RSA modulus N (integer string)",
        "e": "Public exponent e (integer string)",
        "c": "Ciphertext c (integer string)",
    }
    timeout = 60

    def _run(self, n: str, e: str, c: str, **kwargs) -> ToolResult:
        try:
            N, E, C = int(n), int(e), int(c)
        except ValueError as err:
            return ToolResult(False, "", f"Invalid integers: {err}")

        results = []

        # Small e attack
        m = _iroot(C, E)
        if m is not None:
            pt = _int_to_bytes(m)
            results.append(f"[Small-e / eth-root] m={m}\nHex: {pt.hex()}\nASCII: {_safe_decode(pt)}")

        # Wiener's attack
        wiener = _wiener_attack(N, E, C)
        if wiener:
            results.append(f"[Wiener] d={wiener['d']}\nPlaintext: {_safe_decode(wiener['plaintext'])}")

        # FactorDB
        try:
            import requests
            r = requests.get(f"https://factordb.com/api?query={N}", timeout=10)
            data = r.json()
            if data.get("status") == "FF":
                factors = [int(f) for f in data.get("factors", [])]
                if len(factors) == 2:
                    p, q = factors
                    phi = (p-1)*(q-1)
                    d = pow(E, -1, phi)
                    m2 = pow(C, d, N)
                    pt2 = _int_to_bytes(m2)
                    results.append(f"[FactorDB] p={p}, q={q}\nPlaintext: {_safe_decode(pt2)}")
        except Exception:
            pass

        if not results:
            return ToolResult(False, "No automatic attack succeeded. Try factoring N with execute_python + sympy.", "")
        return ToolResult(True, "\n\n".join(results))


class Z3Solve(BaseTool):
    name = "z3_solve"
    description = (
        "Run z3 SMT constraint solver. Provide Python code that imports and uses z3 "
        "to model constraints, then prints the solution."
    )
    args_schema = {"code": "Python code using z3 library. Must print result."}
    timeout = 60

    def _run(self, code: str, **kwargs) -> ToolResult:
        import subprocess, sys, tempfile, os
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as f:
            f.write("from z3 import *\n" + code)
            tmp = f.name
        try:
            r = subprocess.run([sys.executable, tmp], capture_output=True, text=True, timeout=self.timeout)
            return ToolResult(r.returncode == 0, (r.stdout + r.stderr)[:4000])
        except subprocess.TimeoutExpired:
            return ToolResult(False, "", "z3 timed out")
        finally:
            os.unlink(tmp)


class XORBruteforce(BaseTool):
    name = "xor_bruteforce"
    description = "Bruteforce XOR key. mode='single' tries all 256 single-byte keys. mode='multi' cracks repeating key."
    args_schema = {
        "data": "Hex-encoded ciphertext",
        "max_keylen": "Max key length for repeating XOR (default 16)",
        "mode": "'single' or 'multi'",
    }
    timeout = 30

    def _run(self, data: str, max_keylen: int = 16, mode: str = "single", **kwargs) -> ToolResult:
        try:
            ct = bytes.fromhex(data.replace(" ", ""))
        except ValueError:
            ct = data.encode()

        if mode == "single":
            best = sorted(
                [(k, sum(1 for b in bytes(x ^ k for x in ct) if chr(b) in string.printable), bytes(x ^ k for x in ct))
                 for k in range(256)],
                key=lambda x: -x[1]
            )
            lines = ["Top 5 single-byte XOR keys:"]
            for key, score, pt in best[:5]:
                lines.append(f"  key=0x{key:02x} score={score}: {pt[:80]!r}")
            return ToolResult(True, "\n".join(lines))

        # Multi-byte repeating XOR
        kl = _guess_xor_keylen(ct, int(max_keylen))
        key = _crack_repeating_xor(ct, kl)
        pt = bytes(a ^ b for a, b in zip(ct, (key * (len(ct)//len(key)+1))[:len(ct)]))
        return ToolResult(True, f"Key len={kl}, key={key.hex()} ({_safe_decode(key)})\nPlaintext: {_safe_decode(pt[:400])}")


class DetectCipher(BaseTool):
    name = "detect_cipher"
    description = "Analyze ciphertext to identify algorithm: Base64, hex, Caesar, Vigenere, XOR, AES-ECB."
    args_schema = {"ciphertext": "Ciphertext string to analyze"}
    timeout = 10

    def _run(self, ciphertext: str, **kwargs) -> ToolResult:
        ct = ciphertext.strip()
        lines = [f"Length: {len(ct)} chars"]

        if re.match(r'^[A-Za-z0-9+/=]+$', ct):
            try:
                dec = base64.b64decode(ct + "==")
                lines.append(f"[Base64] Decoded: {dec[:100]!r}")
            except Exception:
                pass

        if re.match(r'^[0-9a-fA-F\s]+$', ct.replace("\n","")):
            try:
                dec = bytes.fromhex(ct.replace(" ","").replace("\n",""))
                lines.append(f"[Hex] Decoded: {dec[:100]!r}")
            except Exception:
                pass

        if all(c.isalpha() or c.isspace() for c in ct):
            ic = _index_of_coincidence(ct.upper())
            lines.append(f"IC={ic:.4f} ({'mono-alpha / Caesar' if ic>0.06 else 'Vigenere/XOR' if ic>0.04 else 'random'})")
            shift, dec = _crack_caesar(ct)
            lines.append(f"Caesar shift={shift}: {dec[:80]}")

        blocks = [ct[i:i+32] for i in range(0, len(ct), 32)]
        if len(blocks) != len(set(blocks)):
            lines.append("[AES-ECB DETECTED] Repeating 16-byte blocks!")

        return ToolResult(True, "\n".join(lines))


class EncodingCascade(BaseTool):
    name = "decode_cascade"
    description = "Try all common encodings: base64, base32, hex, rot13, URL decode, binary. Returns all that work."
    args_schema = {"data": "Encoded string to try decoding"}
    timeout = 10

    def _run(self, data: str, **kwargs) -> ToolResult:
        d = data.strip()
        results = []
        decoders = [
            ("base64", lambda x: base64.b64decode(x + "==").decode(errors="replace")),
            ("base32", lambda x: base64.b32decode(x.upper()).decode(errors="replace")),
            ("hex",    lambda x: bytes.fromhex(x.replace(" ","")).decode(errors="replace")),
            ("rot13",  lambda x: x.translate(str.maketrans(
                "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
                "NOPQRSTUVWXYZABCDEFGHIJKLMnopqrstuvwxyzabcdefghijklm"))),
            ("url",    lambda x: __import__("urllib.parse", fromlist=["unquote"]).unquote(x)),
        ]
        for name, fn in decoders:
            try:
                out = fn(d)
                if out and out != d and len([c for c in out if 32 <= ord(c) < 127]) > len(out)*0.7:
                    results.append(f"[{name}] {out[:200]!r}")
            except Exception:
                pass
        return ToolResult(bool(results), "\n".join(results) if results else "No encoding matched.")


class HashCrack(BaseTool):
    name = "hash_crack"
    description = "Detect hash type and attempt to crack it using common wordlists or rainbow tables."
    args_schema = {
        "hash_value": "Hash string to crack",
        "wordlist": "Path to wordlist (default: tries common passwords)",
    }
    timeout = 60

    def _run(self, hash_value: str, wordlist: str = None, **kwargs) -> ToolResult:
        h = hash_value.strip()
        hash_type = _detect_hash_type(h)
        results = [f"Hash: {h}", f"Detected type: {hash_type}"]

        # Try hashcat/john if available
        r = run_subprocess(["hashcat", "--version"], timeout=5)
        if r.success and wordlist:
            mode_map = {"md5": "0", "sha1": "100", "sha256": "1400", "sha512": "1700"}
            mode = mode_map.get(hash_type, "0")
            r2 = run_subprocess(["hashcat", "-m", mode, "-a", "0", h, wordlist, "--force", "--quiet"], timeout=self.timeout)
            if r2.success and r2.output.strip():
                results.append(f"[CRACKED] {r2.output.strip()}")
                return ToolResult(True, "\n".join(results))

        # Fallback: brute force common passwords
        import hashlib
        common = ["password", "123456", "admin", "flag", "ctf", "secret", "root", "toor",
                  "password1", "letmein", "qwerty", "abc123", "monkey", "dragon", "master",
                  "login", "welcome", "shadow", "sunshine", "trustno1", "iloveyou"]
        for word in common:
            for algo in ["md5", "sha1", "sha256", "sha512"]:
                if hashlib.new(algo, word.encode()).hexdigest() == h:
                    results.append(f"[CRACKED] {algo}({word}) = {h}")
                    return ToolResult(True, "\n".join(results))

        results.append("Not cracked with common passwords. Try execute_python with a larger wordlist.")
        return ToolResult(False, "\n".join(results))


class VigenereCrack(BaseTool):
    name = "vigenere_crack"
    description = "Crack Vigenère cipher using Kasiski examination and Index of Coincidence analysis."
    args_schema = {"ciphertext": "Vigenère-encrypted text (letters only)"}
    timeout = 15

    def _run(self, ciphertext: str, **kwargs) -> ToolResult:
        ct = "".join(c.upper() for c in ciphertext if c.isalpha())
        if len(ct) < 20:
            return ToolResult(False, "", "Ciphertext too short for statistical attack")

        # Kasiski: find repeated trigrams
        key_len = _kasiski_key_length(ct)
        results = [f"Estimated key length: {key_len}"]

        # Crack each position with frequency analysis
        key = ""
        for i in range(key_len):
            column = ct[i::key_len]
            best_shift = max(range(26), key=lambda s: sum(
                (column.count(chr((j + s) % 26 + 65)) / len(column) - freq) ** 2
                for j, freq in enumerate(_ENGLISH_FREQ)
            ) * -1)
            key += chr(best_shift + 65)

        # Decrypt
        pt = ""
        ki = 0
        for c in ciphertext:
            if c.isalpha():
                shift = ord(key[ki % len(key)]) - 65
                base = 65 if c.isupper() else 97
                pt += chr((ord(c.upper()) - 65 - shift) % 26 + base)
                ki += 1
            else:
                pt += c

        results.append(f"Key: {key}")
        results.append(f"Plaintext: {pt[:500]}")
        return ToolResult(True, "\n".join(results))


# ── Helpers ───────────────────────────────────────────────────────────────────

_ENGLISH_FREQ = [0.082, 0.015, 0.028, 0.043, 0.127, 0.022, 0.020, 0.061, 0.070,
                 0.002, 0.008, 0.040, 0.024, 0.067, 0.075, 0.019, 0.001, 0.060,
                 0.063, 0.091, 0.028, 0.010, 0.023, 0.001, 0.020, 0.001]


def _detect_hash_type(h: str) -> str:
    length_map = {32: "md5", 40: "sha1", 64: "sha256", 128: "sha512"}
    return length_map.get(len(h), f"unknown (len={len(h)})")


def _kasiski_key_length(ct: str) -> int:
    from math import gcd
    from functools import reduce
    distances = []
    for size in range(3, 6):
        seen = {}
        for i in range(len(ct) - size):
            tri = ct[i:i + size]
            if tri in seen:
                distances.append(i - seen[tri])
            else:
                seen[tri] = i
    if not distances:
        # Fallback: IC method
        best_kl, best_ic = 1, 0
        for kl in range(2, 20):
            avg_ic = sum(_index_of_coincidence(ct[i::kl]) for i in range(kl)) / kl
            if avg_ic > best_ic:
                best_ic, best_kl = avg_ic, kl
        return best_kl
    return reduce(gcd, distances[:10])

def _iroot(n, k):
    if n == 0: return 0
    g = int(round(n ** (1/k)))
    for m in range(max(0, g-2), g+3):
        if m**k == n: return m
    return None

def _int_to_bytes(n):
    return n.to_bytes((n.bit_length() + 7) // 8, "big")

def _safe_decode(b):
    return b.decode("utf-8", errors="replace") if isinstance(b, bytes) else str(b)

def _wiener_attack(N, E, C):
    try:
        cf = []
        a, b = E, N
        while b:
            cf.append(a // b); a, b = b, a % b
        n0, n1, d0, d1 = 1, cf[0], 0, 1
        for x in cf[1:]:
            n0, n1 = n1, x*n1+n0
            d0, d1 = d1, x*d1+d0
            if n1 == 0: continue
            phi = (E*d1-1)//n1
            disc = (N-phi+1)**2 - 4*N
            if disc >= 0 and int(math.isqrt(disc))**2 == disc:
                m = pow(C, d1, N)
                return {"d": d1, "plaintext": _int_to_bytes(m)}
    except Exception:
        pass
    return None

def _guess_xor_keylen(ct, max_len):
    best, best_d = 2, float("inf")
    for kl in range(2, min(max_len+1, len(ct)//4)):
        chunks = [ct[i:i+kl] for i in range(0,4*kl,kl)][:4]
        ds = [bin(int.from_bytes(bytes(a^b for a,b in zip(chunks[i],chunks[j])),"big")).count("1")/kl
              for i in range(len(chunks)) for j in range(i+1,len(chunks))]
        avg = sum(ds)/len(ds) if ds else float("inf")
        if avg < best_d: best_d, best = avg, kl
    return best

def _crack_repeating_xor(ct, kl):
    key = []
    for i in range(kl):
        block = bytes(ct[j] for j in range(i, len(ct), kl))
        best = max(range(256), key=lambda k: sum(1 for b in bytes(x^k for x in block) if chr(b) in string.printable))
        key.append(best)
    return bytes(key)

def _index_of_coincidence(text):
    n = len(text)
    if n < 2: return 0.0
    freq = Counter(c for c in text if c.isalpha())
    return sum(f*(f-1) for f in freq.values()) / (n*(n-1))

def _crack_caesar(ct):
    best, bk, bp = 0, 0, ct
    for shift in range(26):
        pt = "".join(chr((ord(c)-65-shift)%26+65) if c.isupper() else
                     chr((ord(c)-97-shift)%26+97) if c.islower() else c for c in ct)
        score = sum(1 for c in pt if c.lower() in "etaoinshrdlu")
        if score > best: best, bk, bp = score, shift, pt
    return bk, bp
