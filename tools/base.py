"""
tools/base.py
Abstract base class for all 0xSolver tools.
Every tool: has a name, description, args schema, timeout, and a run() method.
"""

from abc import ABC, abstractmethod
from typing import Any, Dict
import subprocess
import threading
import time


class ToolResult:
    """Structured return type for all tool calls."""

    def __init__(self, success: bool, output: str, error: str = ""):
        self.success = success
        self.output = output
        self.error = error

    def __str__(self) -> str:
        if self.success:
            return self.output
        return f"[TOOL ERROR] {self.error}\n{self.output}"


class BaseTool(ABC):
    """
    Abstract base for every tool in 0xSolver.
    Subclasses must implement: name, description, args_schema, _run().
    """

    name: str = ""
    description: str = ""
    args_schema: Dict[str, str] = {}  # {"arg_name": "description"}
    timeout: int = 30  # seconds

    @abstractmethod
    def _run(self, **kwargs) -> ToolResult:
        """Core logic — implemented by each tool."""
        ...

    def run(self, args: Dict[str, Any]) -> str:
        """
        Public entry point. Validates args, runs with timeout, returns string.
        Called by the agent's tool dispatcher.
        """
        result_holder = [None]
        error_holder = [None]

        def target():
            try:
                result_holder[0] = self._run(**args)
            except Exception as exc:
                error_holder[0] = exc

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        thread.join(timeout=self.timeout)

        if thread.is_alive():
            return f"[TIMEOUT] Tool '{self.name}' exceeded {self.timeout}s limit. Try a different approach or simpler input."

        if error_holder[0] is not None:
            return f"[EXCEPTION] Tool '{self.name}' raised: {type(error_holder[0]).__name__}: {error_holder[0]}"

        return str(result_holder[0])

    def tool_help(self) -> str:
        """Returns formatted help string for the system prompt."""
        args_str = "\n".join(
            f"    - {k}: {v}" for k, v in self.args_schema.items()
        )
        return f"### {self.name}\n{self.description}\nArguments:\n{args_str}"


def run_subprocess(cmd: list, timeout: int = 30, input_data: str = None) -> ToolResult:
    """
    Helper: run a shell command safely with timeout.
    Used by most tools internally.
    """
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            input=input_data,
        )
        output = proc.stdout + proc.stderr
        return ToolResult(
            success=(proc.returncode == 0),
            output=output[:8000],  # cap output at 8KB
            error="" if proc.returncode == 0 else f"Exit code {proc.returncode}",
        )
    except subprocess.TimeoutExpired:
        return ToolResult(False, "", f"Command timed out after {timeout}s")
    except FileNotFoundError as exc:
        return ToolResult(False, "", f"Command not found: {exc}")
    except Exception as exc:
        return ToolResult(False, "", f"Subprocess error: {exc}")
