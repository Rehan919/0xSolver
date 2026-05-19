"""
prompts/categories.py
Per-category expert context injected into the system prompt.
"""

CATEGORY_PROMPTS = {
    "pwn": """
You are analyzing a BINARY EXPLOITATION challenge. Focus on:
- Buffer overflows (stack, heap), format string bugs, use-after-free, integer overflows
- Protections: checksec output → NX/DEP, PIE, stack canary, RELRO
- Techniques: ret2libc, ROP chains, ret2plt, FSOP, heap grooming, fastbin/tcache attacks
- Tools: pwntools (primary), radare2 (analysis), ROPgadget (gadgets)
- Always check: are there obvious format string bugs (%n, %p)? Is gets/strcpy used (overflow)?
- Typical flag path: find bug → craft payload → get shell → cat flag.txt
- libc version matters — check for libc file in challenge, or fingerprint via leak
""",

    "rev": """
You are analyzing a REVERSE ENGINEERING challenge. Focus on:
- File triage first: ELF/PE/Mach-O, architecture, packing (UPX, custom), obfuscation
- Static analysis: strings (flag might be hardcoded!), imports, function names
- Decompile critical functions: main(), check(), validate(), verify()
- Common patterns: XOR encoding, base64 scrambled, custom substitution, VM interpreter
- Anti-debug: ptrace checks, timing, SIGILL — patch them with radare2 or ignore with angr
- angr symbolic execution: when input validation is complex, let angr find the correct input
- Always try: strings | grep -i flag first — flag might be plaintext
""",

    "web": """
You are analyzing a WEB EXPLOITATION challenge. Focus on:
- Fingerprint: server headers (X-Powered-By, Server), framework (Django, Flask, Laravel, Express)
- Common vulns: SQL injection (error-based, blind, time-based), SSTI, LFI/RFI, SSRF, XXE, IDOR
- Always check: /robots.txt, /.git/, /admin, /api/v1, /swagger, source code comments
- Cookies: decode base64, check for pickled objects, check JWT (decode + test alg:none)
- SSTI: test {{7*7}} (Jinja2/Twig), ${7*7} (Freemarker), <%= 7*7 %> (ERB)
- SQLi payloads: ' OR '1'='1, ' UNION SELECT 1,2,3--, time-based: ' AND SLEEP(5)--
- After SQLi: dump users table → crack hashes → find admin panel → flag
""",

    "crypto": """
You are analyzing a CRYPTOGRAPHY challenge. Focus on:
- Identify algorithm from ciphertext properties (length, charset, structure, blocks)
- RSA attacks: small e (cube root), common factor (gcd), Wiener (large d), textbook RSA (no padding)
- Classical ciphers: Caesar, Vigenère (Kasiski), substitution (frequency analysis), Playfair
- XOR: if ciphertext repeats → repeating key XOR → Kasiski + IC to find key length
- AES weaknesses: ECB (identical blocks leak patterns), IV reuse in CBC, padding oracle
- Hash: MD5/SHA1 length extension, hash collision (if using old hashes)
- z3 SMT solver: use for constraint satisfaction problems, CRC reverse, custom hash reverse
- Always try: base64 decode, hex decode, rot13 on ciphertext first (sometimes it's simple!)
""",

    "forensics": """
You are analyzing a FORENSICS or STEGANOGRAPHY challenge. Focus on:
- File triage: magic bytes, entropy (high = encrypted/compressed, ~8.0), EXIF metadata
- Image stego: steghide (try empty password), zsteg (PNG/BMP LSB), strings in image
- Hidden files: binwalk (embedded ZIPs, PNGs in JPG, firmware), foremost, photorec
- PCAP analysis: follow TCP/HTTP/FTP streams, extract files (HTTP objects), find credentials
- Memory dumps (.dmp, .mem): volatility2/3 — pslist, cmdline, filescan, dumpfiles
- Deleted files: check for file signatures in hex, reconstruct from fragments
- LSB extraction: first/last bits of R/G/B channels, alpha channel
- Zip files: encrypted → try rockyou wordlist, known plaintext, CRC attack
""",

    "misc": """
You are analyzing a MISC challenge. Focus on:
- Encoding chains: try base64 → hex → rot13 → morse → binary → URL → HTML entities
- Esoteric languages: Brainfuck (>+-<[]), Ook!, Malbolge, Whitespace, Piet
- Logic/math puzzles: use z3 SMT solver or sympy to brute force constraints
- OSINT: reverse image search (TinEye/Google Lens), username search, geolocation from EXIF
- Network: nmap scan if IP given, netcat to service, banner grab for version
- Custom protocol: analyze packets, reverse the protocol format
- QR codes: decode with qr tools or PIL; damaged QR → fix alignment patterns
- Audio: spectrogram (Audacity/stegano), DTMF tones, Morse in audio, LSB in WAV
""",

    "pwn,rev": "Binary challenge — apply both PWN and REV methodologies.",
    "web,crypto": "Web challenge with cryptographic elements — analyze JWT, encrypted cookies, or client-side crypto.",
}
