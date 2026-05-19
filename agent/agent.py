"""
agent/agent.py
0xSolver — Main CTF Agent.
Orchestrates: LLM → parser → tool dispatcher → memory → result.
"""

import re
import yaml
import time
from pathlib import Path
from typing import Optional, Callable
from rich.console import Console

from agent.llm import OllamaLLM
from agent.parser import ReActParser, FlagExtractor, AgentStep
from agent.memory import AgentMemory
from agent.category import CategoryDetector
from prompts import build_system_prompt, REACT_FORMAT, REACT_EXAMPLES
from tools.base import BaseTool

console = Console()


class CTFAgent:
    """
    ReAct agent that solves CTF challenges autonomously.
    Loop: think → act → observe → repeat until flag found or max_iterations.
    """

    def __init__(
        self,
        config_path: str = "config.yaml",
        verbose: bool = True,
        stream_callback: Optional[Callable[[str], None]] = None,
    ):
        self.verbose = verbose
        self.stream_callback = stream_callback

        with open(config_path, "r") as f:
            self.config = yaml.safe_load(f)

        model_cfg = self.config.get("model", {})
        agent_cfg = self.config.get("agent", {})
        gpu_cfg = self.config.get("gpu", {})

        self.llm = OllamaLLM(
            primary_model=model_cfg.get("primary", "deepseek-coder:6.7b"),
            fallback_model=model_cfg.get("fallback", "deepseek-coder:1.3b"),
            temperature=model_cfg.get("temperature", 0.2),
            max_tokens=model_cfg.get("max_tokens", 4096),
            ollama_url=model_cfg.get("ollama_url", "http://localhost:11434"),
            gpu_config=gpu_cfg,
        )

        self.parser = ReActParser()
        self.memory = AgentMemory(window_size=agent_cfg.get("memory_window", 8))
        self.category_detector = CategoryDetector()
        self.max_iterations = agent_cfg.get("max_iterations", 15)
        self.tool_timeout = agent_cfg.get("tool_timeout", 30)

        self._tools: dict[str, BaseTool] = {}
        self._register_tools()

    def _register_tools(self):
        from tools.file_analysis import AutoTriage, FileInfo, HexDump, EntropyCheck
        from tools.code_exec import PythonREPL
        from tools.crypto import RSAAttack, Z3Solve, XORBruteforce, DetectCipher, EncodingCascade, HashCrack, VigenereCrack

        tools = [
            AutoTriage(),
            FileInfo(),
            HexDump(),
            EntropyCheck(),
            PythonREPL(),
            RSAAttack(),
            Z3Solve(),
            XORBruteforce(),
            DetectCipher(),
            EncodingCascade(),
            HashCrack(),
            VigenereCrack(),
        ]

        try:
            from tools.pwn import PwnTools
            tools.append(PwnTools())
        except ImportError:
            pass

        try:
            from tools.reversing import Disassembler, GhidraDecompile, AngrSolve
            tools.append(Disassembler())
            tools.append(GhidraDecompile())
            tools.append(AngrSolve())
        except ImportError:
            pass

        try:
            from tools.web import WebFetcher, SQLMap, SSTITest, BrowserRun
            tools.append(WebFetcher())
            tools.append(SQLMap())
            tools.append(SSTITest())
            tools.append(BrowserRun())
        except ImportError:
            pass

        try:
            from tools.forensics import PcapAnalyzer, Steghide, BinwalkExtract, MetadataExtract, ImageLSB
            tools.append(PcapAnalyzer())
            tools.append(Steghide())
            tools.append(BinwalkExtract())
            tools.append(MetadataExtract())
            tools.append(ImageLSB())
        except ImportError:
            pass

        for tool in tools:
            self._tools[tool.name] = tool

    def _build_tool_descriptions(self) -> str:
        # Only include tool name + one-line description to save tokens
        lines = []
        for tool in self._tools.values():
            lines.append(f"- {tool.name}: {tool.description}")
        return "\n".join(lines)

    def _build_system(self, category: Optional[str] = None) -> str:
        tool_descriptions = self._build_tool_descriptions()
        system = build_system_prompt(tool_descriptions, self.max_iterations, category)
        system += "\n\n" + REACT_FORMAT
        # Skip REACT_EXAMPLES to stay within 4K context for small models
        return system

    def _dispatch(self, action: str, action_input: dict) -> str:
        tool = self._tools.get(action)
        if not tool:
            available = ", ".join(sorted(self._tools.keys()))
            return f"[TOOL NOT FOUND] '{action}'. Available: {available}"

        return tool.run(action_input)

    def _stream(self, text: str):
        if self.stream_callback:
            self.stream_callback(text)
        if self.verbose:
            console.print(text, end="")

    def solve(
        self,
        challenge: str,
        file_path: Optional[str] = None,
        url: Optional[str] = None,
        category: Optional[str] = None,
    ) -> dict:
        """
        Main entry point. Returns dict with keys: flag, iterations, trace, error.
        """
        self.memory.reset()
        self._stream("\n[0xSolver] Starting solve...\n")

        if not category:
            category = self.category_detector.detect(
                file_path=file_path,
                description=challenge,
                url=url,
            )
            self._stream(f"[0xSolver] Detected category: {category}\n")

        system_prompt = self._build_system(category)
        self.memory.add_system(
            f"Challenge: {challenge}\nFile: {file_path or 'none'}\nURL: {url or 'none'}\nCategory: {category}"
        )

        if self.llm.check_ollama():
            model = self.llm.select_model()
            self._stream(f"[0xSolver] Using model: {model}\n")
        else:
            return {
                "flag": None,
                "iterations": 0,
                "trace": [],
                "error": "Ollama is not running. Start with: ollama serve",
            }

        flag = None
        error = None

        for i in range(self.max_iterations):
            self.memory.add_thought(f"[Iteration {i+1}/{self.max_iterations}]")

            context = self.memory.build_prompt_suffix()
            full_prompt = f"{system_prompt}\n\n## Conversation so far:\n{context}\n\n## Your next step:"

            try:
                response = self.llm.generate(
                    full_prompt,
                    system=system_prompt,
                    stream_callback=self._stream,
                )
            except Exception as exc:
                error = str(exc)
                break

            step = self.parser.parse(response)
            self.memory.add_thought(step.thought)

            if step.final_answer:
                flag = FlagExtractor.extract(step.final_answer) or step.final_answer
                self._stream(f"\n[0xSolver] FLAG FOUND: {flag}\n")
                break

            if step.parse_error:
                self._stream(f"\n[0xSolver] Parse warning: {step.parse_error}\n")
                self.memory.add_observation(f"Parse warning: {step.parse_error}")
                continue

            if step.action:
                self.memory.add_action(step.action, step.action_input or {})
                obs = self._dispatch(step.action, step.action_input or {})
                self.memory.add_observation(obs)
                self._stream(f"\n[TOOL] {step.action} → {obs[:200]}\n")

                found = FlagExtractor.extract(obs)
                if found:
                    flag = found
                    self._stream(f"\n[0xSolver] FLAG in output: {flag}\n")
                    break

        return {
            "flag": flag,
            "iterations": i + 1,
            "trace": self.memory.get_full_trace(),
            "error": error,
            "category": category,
        }