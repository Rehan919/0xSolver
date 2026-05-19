"""
tools/web.py
Web exploitation tools: HTTP fetcher, SQL injection, SSTI, cookie decoder, JWT checker.
"""

import base64
import json
import re
import subprocess
import tempfile
import os
import urllib.parse
from tools.base import BaseTool, ToolResult, run_subprocess


class WebFetcher(BaseTool):
    name = "web_fetch"
    description = "Fetch a URL via HTTP/HTTPS. Returns status, headers, and body."
    args_schema = {
        "url": "Target URL",
        "method": "HTTP method (GET/POST/HEAD, default: GET)",
        "data": "POST data or body to send (optional)",
        "headers": "JSON of custom headers (optional)",
    }
    timeout = 15

    def _run(self, url: str, method: str = "GET", data: str = None, headers: str = None, **kwargs) -> ToolResult:
        import subprocess, sys
        curl_args = ["curl", "-s", "-i", "-X", method.upper(), url]

        if data:
            curl_args += ["--data-raw", data]
        if headers:
            try:
                hdrs = json.loads(headers)
                for k, v in hdrs.items():
                    curl_args += ["-H", f"{k}: {v}"]
            except Exception:
                pass

        r = run_subprocess(curl_args, timeout=self.timeout)
        if not r.success:
            return ToolResult(False, "", f"curl failed: {r.error}")
        return ToolResult(True, r.output[:8000])


class SQLMap(BaseTool):
    name = "sqlmap_scan"
    description = "Run sqlmap automated SQL injection scanner on a URL."
    args_schema = {
        "url": "Target URL to scan",
        "data": "POST data string (optional)",
        "level": "Scan level 1-5 (default: 1)",
        "risk": "Risk level 1-3 (default: 1)",
    }
    timeout = 60

    def _run(self, url: str, data: str = None, level: int = 1, risk: int = 1, **kwargs) -> ToolResult:
        args = ["sqlmap", "-u", url, "--batch", "--level", str(level), "--risk", str(risk), "--text-only"]
        if data:
            args += ["--data", data]

        r = run_subprocess(args, timeout=self.timeout)
        return ToolResult(r.success, r.output[:8000])


class SSTITest(BaseTool):
    name = "ssti_test"
    description = "Test a URL or parameter for Server-Side Template Injection. Tries multiple payload patterns."
    args_schema = {
        "url": "Target URL",
        "param": "Parameter name to inject into",
        "payload": "Custom SSTI payload (optional, auto-tests if not provided)",
    }
    timeout = 20

    PAYLOADS = [
        ("{{7*7}}", "Jinja2/Twig"),
        ("${7*7}", "Freemarker"),
        ("<%= 7*7 %>", "ERB"),
        ("{{7*'7'}}", "Handlebars"),
        ("{#var#}", "Mako"),
    ]

    def _run(self, url: str, param: str = None, payload: str = None, **kwargs) -> ToolResult:
        results = []

        if payload:
            test_payloads = [(payload, "custom")]
        else:
            test_payloads = self.PAYLOADS

        for pay, name in test_payloads:
            encoded = urllib.parse.quote(pay)
            test_url = url if "?" in url else f"{url}?{param or 'q'}={encoded}"
            r = run_subprocess(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-G", "--data-urlencode", f"{param or 'q'}={pay}", url], timeout=10)
            if r.success:
                results.append(f"[{name}] Status: {r.output.strip()} | Payload: {pay}")

        return ToolResult(True, "\n".join(results))


class CookieDecoder(BaseTool):
    name = "decode_cookie"
    description = "Decode Flask (pickle), Django, or generic base64 cookies."
    args_schema = {"cookie": "Cookie value to decode", "type": "Type: flask, django, base64 (default: auto-detect)"}
    timeout = 10

    def _run(self, cookie: str, type: str = "auto", **kwargs) -> ToolResult:
        try:
            if type == "base64" or type == "auto":
                try:
                    dec = base64.b64decode(cookie + "==")
                    return ToolResult(True, f"[Base64] {dec[:200]!r}")
                except Exception:
                    pass

            if type == "flask" or type == "auto":
                try:
                    import flask_unsign
                    dec = flask_unsign.decode(cookie)
                    return ToolResult(True, f"[Flask] {dec}")
                except Exception:
                    pass

            return ToolResult(False, "", "Could not decode cookie. Try execute_python for manual decoding.")
        except Exception as exc:
            return ToolResult(False, "", str(exc))


class JWTDecoder(BaseTool):
    name = "jwt_decode"
    description = "Decode JWT token (header + payload). Optionally test alg:none vulnerability."
    args_schema = {
        "token": "JWT token string",
        "test_algo": "Test alg:none attack (default: false)",
        "secret": "Secret to use for HS256 brute force (optional)",
    }
    timeout = 30

    def _run(self, token: str, test_algo: bool = False, secret: str = None, **kwargs) -> ToolResult:
        try:
            parts = token.split(".")
            if len(parts) != 3:
                return ToolResult(False, "", "Invalid JWT format (expected 3 parts)")

            header = json.loads(base64.urlsafe_b64decode(parts[0] + "=="))
            payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=="))

            results = [
                f"[JWT HEADER] {json.dumps(header, indent=2)}",
                f"[JWT PAYLOAD] {json.dumps(payload, indent=2)}",
            ]

            if test_algo or header.get("alg") == "none":
                results.append("[VULN] alg:none detected! Token may be forgeable.")

            return ToolResult(True, "\n".join(results))
        except Exception as exc:
            return ToolResult(False, "", f"JWT decode error: {exc}")


class SSRFTest(BaseTool):
    name = "ssrf_test"
    description = "Test URL parameters for SSRF by injecting common internal addresses."
    args_schema = {"url": "Target URL with parameter placeholder", "param": "Parameter name"}
    timeout = 20

    def _run(self, url: str, param: str = None, **kwargs) -> ToolResult:
        payloads = [
            ("http://localhost/", "localhost"),
            ("http://127.0.0.1/", "127.0.0.1"),
            ("http://169.254.169.254/", "AWS metadata"),
            ("file:///etc/passwd", "LFI file"),
        ]
        results = []

        for pay, desc in payloads:
            r = run_subprocess(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "5", "-G", "--data-urlencode", f"{param or 'url'}={pay}", url], timeout=10)
            status = r.output.strip() if r.success else "ERR"
            results.append(f"[{desc}] Status: {status} | Payload: {pay}")

        return ToolResult(True, "\n".join(results))


class BrowserRun(BaseTool):
    name = "run_browser"
    description = "Load a URL in a headless browser (Playwright) for JS-heavy sites. Returns rendered HTML + console logs."
    args_schema = {
        "url": "URL to visit",
        "wait": "Seconds to wait for JS to execute (default: 3)",
        "script": "Optional JS to execute in page context",
    }
    timeout = 30

    def _run(self, url: str, wait: int = 3, script: str = None, **kwargs) -> ToolResult:
        import subprocess, sys, tempfile, os
        script_line = f"result = await page.evaluate('{script}')" if script else "result = None"
        code = f"""
import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        logs = []
        page.on("console", lambda msg: logs.append(msg.text))
        await page.goto("{url}", wait_until="networkidle", timeout=15000)
        await asyncio.sleep({int(wait)})
        {script_line}
        html = await page.content()
        await browser.close()
        print("=== CONSOLE LOGS ===")
        for l in logs[:20]:
            print(l)
        print("=== PAGE HTML (first 4000 chars) ===")
        print(html[:4000])
        if result:
            print("=== JS RESULT ===")
            print(result)

asyncio.run(main())
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as f:
            f.write(code)
            tmp = f.name
        try:
            r = subprocess.run([sys.executable, tmp], capture_output=True, text=True, timeout=self.timeout)
            return ToolResult(r.returncode == 0, (r.stdout + r.stderr)[:6000])
        except subprocess.TimeoutExpired:
            return ToolResult(False, "", "Browser timed out")
        finally:
            os.unlink(tmp)