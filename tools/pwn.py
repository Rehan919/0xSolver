"""
tools/pwn.py
Binary exploitation tools: disassembly, ROP gadget search, pwntools exploit runner.
"""

import os
import re
import struct
from tools.base import BaseTool, ToolResult, run_subprocess


class Disassemble(BaseTool):
    name = "disassemble"
    description = "Disassemble functions from a binary using objdump or radare2."
    args_schema = {
        "file": "Path to binary",
        "function": "Function name to disassemble (default: main)",
        "count": "Max instructions to show (default 50)",
    }
    timeout = 30

    def _run(self, file: str, function: str = "main", count: int = 50, **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        r = run_subprocess(["objdump", "-d", "-M", "intel", "--no-show-raw-insn", file], timeout=self.timeout)
        if not r.success:
            return ToolResult(False, "", f"objdump failed: {r.error}")

        lines = r.output.split("\n")
        func_start = None
        output = []
        in_func = False

        for line in lines:
            if f"<{function}>:" in line:
                in_func = True
                func_start = line.split()[0]
            elif in_func:
                if re.match(r"^[0-9a-f]+ <", line) and f"<{function}>:" not in line:
                    break
                output.append(line)
                if len(output) >= int(count):
                    break

        if not output:
            return ToolResult(False, "", f"Function '{function}' not found in binary")
        return ToolResult(True, "\n".join(output))


class ROPGadgets(BaseTool):
    name = "rop_gadgets"
    description = "Find ROP gadgets in a binary using ROPgadget tool."
    args_schema = {
        "file": "Path to binary",
        "only": "Filter for specific instruction pattern (default: pop)",
        "max": "Max gadgets to return (default 50)",
    }
    timeout = 30

    def _run(self, file: str, only: str = "pop", max: int = 50, **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        args = ["ropgadget", "--binary", file, "--only", only, "--multibr", "--nojop"]
        r = run_subprocess(args, timeout=self.timeout)
        if not r.success:
            return ToolResult(False, "", f"ROPgadget failed: {r.error}")

        lines = r.output.split("\n")
        gadgets = [l for l in lines if "0x" in l and ":" in l][:int(max)]
        return ToolResult(True, "\n".join(gadgets) if gadgets else "No gadgets found")


class CheckSec(BaseTool):
    name = "checksec"
    description = "Check binary security protections (NX, PIE, canary, RELRO, etc)."
    args_schema = {"file": "Path to binary"}
    timeout = 10

    def _run(self, file: str, **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        r = run_subprocess(["checksec", "--file=" + file], timeout=self.timeout)
        if not r.success:
            return ToolResult(False, "", f"checksec failed: {r.error}")
        return ToolResult(True, r.output)


class RunExploit(BaseTool):
    name = "run_exploit"
    description = "Run a pwntools Python exploit script against a local binary. Returns stdout/stderr."
    args_schema = {"code": "Complete pwntools exploit Python code as string"}
    timeout = 60

    def _run(self, code: str, **kwargs) -> ToolResult:
        import subprocess, sys, tempfile, os
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as f:
            f.write(code)
            tmp = f.name
        try:
            r = subprocess.run(
                [sys.executable, tmp],
                capture_output=True,
                text=True,
                timeout=self.timeout,
                env={**os.environ, "PWNLIB_NOTERM": "1", "PWNLIB_SILENT": "1"},
            )
            output = (r.stdout + "\n" + r.stderr)[:6000]
            return ToolResult(r.returncode == 0, output)
        except subprocess.TimeoutExpired:
            return ToolResult(False, "", "Exploit timed out after 60s")
        finally:
            os.unlink(tmp)


class PwnTools(BaseTool):
    name = "pwn_tools"
    description = "Wrapper combining common pwn tasks: disassemble, checksec, find gadgets, run exploit."
    args_schema = {
        "command": "sub-command: disasm, gadgets, checksec, exploit",
        "file": "Path to binary",
        "function": "Function name (for disasm)",
        "code": "Exploit code (for exploit command)",
    }
    timeout = 60

    def _run(self, command: str, file: str, function: str = None, code: str = None, **kwargs) -> ToolResult:
        cmd_map = {
            "disasm": lambda: Disassemble()._run(file=file, function=function or "main"),
            "gadgets": lambda: ROPGadgets()._run(file=file),
            "checksec": lambda: CheckSec()._run(file=file),
            "exploit": lambda: RunExploit()._run(code=code or ""),
        }
        fn = cmd_map.get(command)
        if not fn:
            return ToolResult(False, "", f"Unknown command: {command}. Use: disasm, gadgets, checksec, exploit")
        return fn()