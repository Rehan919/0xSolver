"""
agent/llm.py
Ollama LLM interface for 0xSolver.
Handles: streaming, model selection, retry logic, fallback, GPU offload.
100% free — runs locally, no API key.
"""

import json
import time
import requests
from typing import Generator, Optional, Callable
from rich.console import Console

console = Console()


class OllamaLLM:
    """
    Interface to Ollama's local REST API.
    Supports streaming output, automatic fallback model, and GPU offload.
    """

    def __init__(
        self,
        primary_model: str = "deepseek-coder:6.7b",
        fallback_model: str = "deepseek-coder:1.3b",
        temperature: float = 0.2,
        max_tokens: int = 4096,
        ollama_url: str = "http://localhost:11434",
        gpu_config: Optional[dict] = None,
    ):
        self.primary_model = primary_model
        self.fallback_model = fallback_model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.base_url = ollama_url.rstrip("/")
        self._active_model: Optional[str] = None

        # GPU configuration with sensible defaults
        self.gpu_config = gpu_config or {}
        self.gpu_mode = str(self.gpu_config.get("mode", "auto")).lower()
        self.num_gpu = int(self.gpu_config.get("num_gpu", -1))
        self.main_gpu = int(self.gpu_config.get("main_gpu", 0))
        self.num_thread = int(self.gpu_config.get("num_thread", 0))
        self.num_ctx_gpu = int(self.gpu_config.get("num_ctx_gpu", 16384))
        self.num_ctx_cpu = int(self.gpu_config.get("num_ctx_cpu", 4096))
        self.auto_select_model = bool(self.gpu_config.get("auto_select_model", True))

        # Cache GPU detection so we don't ping Ollama every call
        self._gpu_detected: Optional[bool] = None
        self._gpu_info: Optional[dict] = None

    # ── Health & Model Management ──────────────────────────────────────────────

    def check_ollama(self) -> bool:
        """Check if Ollama server is running."""
        try:
            resp = requests.get(f"{self.base_url}/api/tags", timeout=5)
            return resp.status_code == 200
        except Exception:
            return False

    def list_models(self) -> list:
        """List all locally available Ollama models."""
        try:
            resp = requests.get(f"{self.base_url}/api/tags", timeout=10)
            data = resp.json()
            return [m["name"] for m in data.get("models", [])]
        except Exception:
            return []

    def is_model_available(self, model: str) -> bool:
        """Check if a specific model is pulled locally."""
        available = self.list_models()
        return any(m.startswith(model.split(":")[0]) for m in available)

    def select_model(self) -> str:
        """
        Pick primary if available, otherwise fall back.
        When auto_select_model is True and GPU is missing, prefer fallback.
        """
        if self._active_model:
            return self._active_model

        prefer_primary = True
        if self.auto_select_model and self.gpu_mode == "auto":
            # On CPU-only systems, prefer the smaller fallback model.
            if not self.has_gpu():
                prefer_primary = False

        order = (
            [self.primary_model, self.fallback_model]
            if prefer_primary
            else [self.fallback_model, self.primary_model]
        )

        for candidate in order:
            if self.is_model_available(candidate):
                self._active_model = candidate
                return candidate

        # Nothing pulled yet — try to fetch the first preferred model.
        target = order[0]
        console.print(f"[cyan]Pulling model '{target}'... (this may take a few minutes)[/cyan]")
        try:
            self._pull_model(target)
            self._active_model = target
        except Exception as exc:
            console.print(f"[red]Failed to pull {target}: {exc}[/red]")
            self._active_model = order[-1]

        return self._active_model

    def _pull_model(self, model: str):
        """Pull model from Ollama registry."""
        import subprocess
        subprocess.run(["ollama", "pull", model], check=True)

    # ── GPU Detection ──────────────────────────────────────────────────────────

    def has_gpu(self) -> bool:
        """True if Ollama reports GPU acceleration is in use."""
        if self.gpu_mode == "cpu":
            return False
        if self.gpu_mode == "gpu":
            return True
        if self._gpu_detected is None:
            self._gpu_detected = self._detect_gpu()
        return self._gpu_detected

    def _detect_gpu(self) -> bool:
        """
        Detect GPU via Ollama's /api/ps. Only returns True if a model is
        currently loaded with VRAM allocated. If no model is loaded, falls
        back to a quick generate ping on the smallest model.
        """
        info = self._fetch_gpu_info()
        if info and info.get("size_vram", 0) > 0:
            return True
        # nvidia-smi is the most reliable signal pre-load
        if self._nvidia_smi_present():
            return True
        return False

    def _fetch_gpu_info(self) -> Optional[dict]:
        """Return dict with size_vram, size, processor for the active model, or None."""
        try:
            resp = requests.get(f"{self.base_url}/api/ps", timeout=5)
            if resp.status_code != 200:
                return None
            data = resp.json()
            for m in data.get("models", []):
                size_vram = int(m.get("size_vram", 0) or 0)
                size = int(m.get("size", 0) or 0)
                processor = m.get("processor") or (
                    "100% GPU" if size_vram and size and size_vram >= size
                    else f"{int(100 * size_vram / size)}% GPU" if size else ""
                )
                self._gpu_info = {
                    "name": m.get("name") or m.get("model"),
                    "size": size,
                    "size_vram": size_vram,
                    "processor": processor,
                }
                return self._gpu_info
        except Exception:
            return None
        return None

    @staticmethod
    def _nvidia_smi_present() -> bool:
        """Cheap check for an NVIDIA driver/GPU on the host."""
        import shutil
        import subprocess
        if not shutil.which("nvidia-smi"):
            return False
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                capture_output=True, text=True, timeout=5,
            )
            return out.returncode == 0 and bool(out.stdout.strip())
        except Exception:
            return False

    def gpu_summary(self) -> dict:
        """Human-friendly GPU status for /check and /api/status."""
        summary = {
            "mode": self.gpu_mode,
            "detected": self.has_gpu(),
            "num_gpu_layers": self.num_gpu,
            "main_gpu": self.main_gpu,
            "num_thread": self.num_thread or "auto",
        }

        # nvidia-smi details (name + VRAM)
        try:
            import shutil
            import subprocess
            if shutil.which("nvidia-smi"):
                out = subprocess.run(
                    ["nvidia-smi",
                     "--query-gpu=name,memory.total,memory.used,driver_version",
                     "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=5,
                )
                if out.returncode == 0 and out.stdout.strip():
                    line = out.stdout.strip().splitlines()[0]
                    name, total, used, driver = [p.strip() for p in line.split(",")]
                    summary["nvidia"] = {
                        "name": name,
                        "vram_total_mb": int(total),
                        "vram_used_mb": int(used),
                        "driver": driver,
                    }
        except Exception:
            pass

        # Active-model offload from Ollama /api/ps
        info = self._fetch_gpu_info()
        if info:
            summary["loaded_model"] = info
        return summary

    # ── Inference ──────────────────────────────────────────────────────────────

    def _build_options(self) -> dict:
        """Construct Ollama options dict, honoring GPU config."""
        has_gpu = self.has_gpu()
        num_ctx = self.num_ctx_gpu if has_gpu else self.num_ctx_cpu
        num_predict = self.max_tokens if has_gpu else min(self.max_tokens, 2048)

        options = {
            "temperature": self.temperature,
            "num_predict": num_predict,
            "num_ctx": num_ctx,
            "repeat_penalty": 1.1,
        }

        # GPU offload — only set when relevant so Ollama defaults still apply on CPU.
        if self.gpu_mode == "cpu":
            options["num_gpu"] = 0
        elif has_gpu:
            # -1 means "use as many layers as fit" (Ollama default), but we set
            # explicitly so the user's config is authoritative.
            if self.num_gpu != -1:
                options["num_gpu"] = self.num_gpu
            options["main_gpu"] = self.main_gpu

        if self.num_thread > 0:
            options["num_thread"] = self.num_thread

        return options

    def generate(
        self,
        prompt: str,
        system: str = "",
        stream_callback: Optional[Callable[[str], None]] = None,
    ) -> str:
        """
        Generate a completion. If stream_callback is provided, streams tokens.
        Auto-scales context window and timeout based on GPU/CPU.
        Returns the full generated text.
        """
        model = self.select_model()
        has_gpu = self.has_gpu()
        timeout = 120 if has_gpu else 300

        payload = {
            "model": model,
            "prompt": prompt,
            "system": system,
            "stream": stream_callback is not None,
            "options": self._build_options(),
        }

        try:
            if stream_callback:
                return self._generate_streaming(payload, stream_callback, timeout)
            else:
                return self._generate_blocking(payload, timeout)

        except requests.exceptions.ConnectionError:
            raise RuntimeError(
                "Cannot connect to Ollama. Make sure it's running:\n"
                "  Windows: ollama serve\n"
                "  Or just start the Ollama app."
            )

    def _generate_blocking(self, payload: dict, timeout: int = 300) -> str:
        """Non-streaming generation."""
        payload["stream"] = False
        resp = requests.post(
            f"{self.base_url}/api/generate",
            json=payload,
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("response", "")

    def _generate_streaming(
        self,
        payload: dict,
        callback: Callable[[str], None],
        timeout: int = 300,
    ) -> str:
        """Streaming generation — calls callback with each token."""
        payload["stream"] = True
        full_response = ""

        with requests.post(
            f"{self.base_url}/api/generate",
            json=payload,
            stream=True,
            timeout=timeout,
        ) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                    token = chunk.get("response", "")
                    if token:
                        full_response += token
                        callback(token)
                    if chunk.get("done", False):
                        break
                except json.JSONDecodeError:
                    continue

        return full_response

    def generate_with_retry(
        self,
        prompt: str,
        system: str = "",
        stream_callback: Optional[Callable[[str], None]] = None,
        max_retries: int = 3,
    ) -> str:
        """Generate with exponential backoff retry."""
        for attempt in range(max_retries):
            try:
                return self.generate(prompt, system, stream_callback)
            except Exception as exc:
                if attempt == max_retries - 1:
                    raise
                wait = 2 ** attempt
                console.print(f"[yellow]LLM error (attempt {attempt+1}): {exc}. Retrying in {wait}s...[/yellow]")
                time.sleep(wait)
        return ""
