"""
tools/reversing.py
Reverse engineering tools: radare2 disassembly, angr symbolic execution, string extraction.
"""

import os
import re
from tools.base import BaseTool, ToolResult, run_subprocess


class Disassembler(BaseTool):
    name = "disassemble"
    description = "Disassemble a binary function using radare2 (r2)."
    args_schema = {
        "file": "Path to binary",
        "function": "Function name (default: main)",
        "bytes": "Show hex bytes alongside instructions (default: true)",
    }
    timeout = 30

    def _run(self, file: str, function: str = "main", bytes: bool = True, **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        hex_flag = "1" if bytes else "0"
        r2_script = f"""
aaa
s sym.{function}
af
pdfB {hex_flag}
""".strip()

        r = run_subprocess(["r2", "-q", "-c", r2_script, file], timeout=self.timeout)
        return ToolResult(r.success, r.output[:6000])


class GhidraDecompile(BaseTool):
    name = "ghidra_decompile"
    description = "Decompile a binary using Ghidra's headless analysis. Exports .c pseudocode."
    args_schema = {
        "file": "Path to binary",
        "function": "Function to decompile (default: main)",
    }
    timeout = 120

    def _run(self, file: str, function: str = "main", **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        import subprocess, sys, tempfile, os
        script = f"""
setPreferences
analyzeHeadless {os.path.dirname(file)} {file} -scriptPath /tmp -postScript dump.java {function}
quit
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".java", delete=False) as f:
            f.write(f"""
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.*;
public class dump extends GhidraScript {{
    public void run() throws Exception {{
        Function f = getFunctionContaining(currentAddress);
        String name = getArgument(\"0\");
        if (name != null) {{
            Function fn = getGlobalFunctions(name).next();
            if (fn != null) f = fn;
        }}
        if (f != null) {{
            println(\"=== DECOMPILED: \" + f.getName() + \" ===\");
            println(getFunctionPrint(f));
        }}
    }}
}}
""")
            script_path = f.name

        try:
            r = subprocess.run(
                ["ghidraRun", "-analysis", "-scriptPath", os.path.dirname(script_path), "-postScript", "dump.java", function, file],
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
            return ToolResult(True, (r.stdout + r.stderr)[:6000])
        except Exception as exc:
            return ToolResult(False, "", f"Ghidra decompile failed: {exc}")
        finally:
            os.unlink(script_path)


class AngrSolve(BaseTool):
    name = "angr_solve"
    description = "Use angr symbolic execution to find valid input for a binary. Provide Python script using angr."
    args_schema = {"code": "Python code using angr. Must print found solutions."}
    timeout = 120

    def _run(self, code: str, **kwargs) -> ToolResult:
        import subprocess, sys, tempfile, os
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as f:
            f.write(code)
            tmp = f.name
        try:
            r = subprocess.run([sys.executable, tmp], capture_output=True, text=True, timeout=self.timeout)
            return ToolResult(r.returncode == 0, (r.stdout + r.stderr)[:6000])
        except subprocess.TimeoutExpired:
            return ToolResult(False, "", "angr timed out (max 120s)")
        finally:
            os.unlink(tmp)


class StringsExtract(BaseTool):
    name = "strings_extract"
    description = "Extract all printable strings from a binary, filtered by minimum length."
    args_schema = {
        "file": "Path to binary",
        "min_len": "Minimum string length (default: 4)",
        "filter": "Only show strings containing this pattern (optional)",
    }
    timeout = 30

    def _run(self, file: str, min_len: int = 4, filter: str = None, **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        r = run_subprocess(["strings", "-n", str(min_len), file], timeout=self.timeout)
        if not r.success:
            return ToolResult(False, "", f"strings failed: {r.error}")

        lines = r.output.strip().split("\n")
        if filter:
            lines = [l for l in lines if filter.lower() in l.lower()]

        return ToolResult(True, "\n".join(lines[:500]))


class RadareAnalyze(BaseTool):
    name = "radare_analyze"
    description = "Run full radare2 analysis on a binary and dump functions/imports/xrefs."
    args_schema = {"file": "Path to binary"}
    timeout = 60

    def _run(self, file: str, **kwargs) -> ToolResult:
        if not os.path.isfile(file):
            return ToolResult(False, "", f"File not found: {file}")

        r2_script = "aaa\nafl\nafi\n"
        r = run_subprocess(["r2", "-q", "-c", r2_script, file], timeout=self.timeout)
        return ToolResult(r.success, r.output[:6000])