"""
tools/code_exec.py
Safe Python REPL — lets the agent write and run exploit code on the fly.
Runs in a subprocess with hard timeout and captured output.
"""

import subprocess
import sys
import tempfile
import os
from tools.base import BaseTool, ToolResult


class PythonREPL(BaseTool):
    name = "execute_python"
    description = (
        "Execute arbitrary Python code. Use this to write exploit scripts, "
        "perform math computations, decode data, test pwntools payloads, "
        "or run any custom logic. The code runs in a sandboxed subprocess."
    )
    args_schema = {
        "code": "Python code to execute (as a string). Full stdlib available. "
                "pwntools, pycryptodome, z3, sympy, requests also importable.",
    }
    timeout = 30

    def _run(self, code: str, **kwargs) -> ToolResult:
        # Write code to a temp file and run it
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".py", delete=False, encoding="utf-8"
        ) as f:
            f.write(code)
            tmp_path = f.name

        try:
            result = subprocess.run(
                [sys.executable, tmp_path],
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
            output = ""
            if result.stdout:
                output += result.stdout
            if result.stderr:
                output += f"\n[STDERR]\n{result.stderr}"

            if not output.strip():
                output = "(no output)"

            return ToolResult(
                success=(result.returncode == 0),
                output=output[:6000],
                error="" if result.returncode == 0 else f"Exit code {result.returncode}",
            )
        except subprocess.TimeoutExpired:
            return ToolResult(False, "", f"Code execution timed out after {self.timeout}s")
        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass
