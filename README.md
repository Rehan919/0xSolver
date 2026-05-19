# 0xSolver — Autonomous CTF AI Agent

> **Fully autonomous, locally-running AI agent that solves CTF challenges across all categories.**
> No paid APIs. No subscriptions. Runs on **CPU** (Intel UHD compatible) **or NVIDIA / Apple Silicon GPU** (auto-detected).

---

## Quick Start

### 1. Install
```batch
# Windows (one-click):
setup.bat

# Or manually:
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Install Ollama + Model
```bash
# Download Ollama: https://ollama.com/download
ollama pull deepseek-coder:6.7b    # Primary (~4GB)
ollama pull deepseek-coder:1.3b    # Fast fallback (~800MB)
```

### 3. Launch

**Web UI:**
```bash
python app.py serve
# → Open http://localhost:5000
```

**CLI:**
```bash
python app.py solve "RSA: N=... e=65537 c=..."
python app.py solve --file challenge.bin
python app.py solve --url http://chall.ctf.io:9001 --category web
python app.py solve --file enc.txt --category crypto
```

**System check:**
```bash
python app.py check
```

---

## Architecture

```
0xSolver
├── agent/          ReAct loop, LLM interface, memory, parser, category detection
├── tools/          pwn, rev, web, crypto, forensics, file_analysis, code_exec
├── prompts/        System prompt, ReAct format, per-category expert prompts
├── ui/             Flask + Socket.IO web server, cyberpunk dark UI
├── training/       Data scraper, formatter, validator, fine-tuning scripts
├── data/           Raw writeups, processed JSONL, eval challenges
└── models/         Fine-tuned weights (after Colab training)
```

### Agent Loop (ReAct)
```
Challenge Input
  → [THOUGHT]  LLM reasons about the problem
  → [ACTION]   LLM picks a tool + arguments
  → [OBSERVE]  Tool executes, returns output
  → [THOUGHT]  LLM analyzes, plans next step
  → ... (up to 15 iterations)
  → [FINAL]    Flag extracted
```

---

## Supported Categories

| Category | Tools Used |
|---|---|
| **PWN** | pwntools, radare2, ROPgadget, checksec |
| **REV** | radare2, Ghidra headless, angr symbolic exec |
| **WEB** | requests, playwright, SQLi/SSTI/LFI scanners |
| **CRYPTO** | z3-solver, pycryptodome, sympy, gmpy2 |
| **FORENSICS** | binwalk, steghide, scapy, pillow, exiftool |
| **MISC** | Python REPL, encoding cascade, file triage |

---

## Model Recommendations (Intel UHD CPU)

| Model | RAM | Speed | Use |
|---|---|---|---|
| `deepseek-coder:1.3b` | ~2GB | ~5 tok/s | Fast recon |
| `deepseek-coder:6.7b` | ~6GB | ~1 tok/s | **Recommended** |
| `mistral:7b` | ~6GB | ~1 tok/s | General reasoning |

---

## GPU Acceleration (NVIDIA / Apple Silicon)

0xSolver runs on CPU by default but will use a GPU automatically when one is
available. Tested on RTX 4050 (6 GB VRAM) — gets roughly **15-25× CPU speed**.

### Quick start (RTX 4050 / any 6 GB+ NVIDIA card)

1. Install the latest NVIDIA driver and the [CUDA-enabled Ollama for Windows](https://ollama.com/download/windows). Ollama auto-detects the GPU; no CUDA toolkit install required for inference.
2. Re-run `setup.bat` — it now detects `nvidia-smi`, pulls `deepseek-coder:6.7b` as the primary model, and installs CUDA PyTorch + bitsandbytes (for optional local fine-tuning).
3. Verify:
   ```bash
   python app.py check
   ```
   You should see `GPU : detected` with your card name and VRAM. When a model is loaded, Ollama reports `100% GPU` for the offload.

### `config.yaml` GPU knobs

```yaml
gpu:
  mode: auto          # auto | gpu | cpu
  num_gpu: -1         # -1 = offload all layers, N = first N layers, 0 = CPU
  main_gpu: 0         # which GPU when multiple are present
  num_thread: 0       # CPU threads for non-offloaded layers (0 = auto)
  num_ctx_gpu: 16384  # context window when GPU is available
  num_ctx_cpu: 4096   # context window when running on CPU
  auto_select_model: true   # promote primary model on GPU, fallback on CPU
```

### Recommended models by VRAM

| VRAM     | Recommended primary             | Notes                                      |
|----------|----------------------------------|--------------------------------------------|
| 4 GB     | `deepseek-coder:1.3b`            | Q4_K_M fits comfortably                    |
| **6 GB** | **`deepseek-coder:6.7b`** (Q4)   | RTX 4050 sweet spot, full GPU offload      |
| 8 GB     | `qwen2.5-coder:7b`               | Stronger coding model, fits at Q4          |
| 12 GB+   | `deepseek-coder:6.7b` (Q5/Q8)    | Higher-quality quants, larger context      |

### Local fine-tuning on GPU

`training/train.py` now auto-detects CUDA and bitsandbytes:

- **Linux / WSL / Colab + bitsandbytes** → 4-bit QLoRA (lowest VRAM)
- **Windows native + CUDA torch**       → fp16 LoRA (no bitsandbytes needed)
- **CPU only**                          → refuses with a Colab pointer

Set the path explicitly in `config.yaml` if you want to override autodetect:

```yaml
training:
  quantization: auto   # auto | 4bit | fp16
```

> RTX 4050 (6 GB) can fine-tune `deepseek-coder:1.3b` comfortably. For
> `deepseek-coder:6.7b` you generally need 12 GB+ VRAM or QLoRA on Colab.

---

## Fine-Tuning (Optional — Free on Google Colab T4)

```bash
# 1. Collect training data
python training/scraper.py          # Scrape CTFtime writeups
python training/formatter.py        # Format to JSONL
python training/validator.py        # Validate + deduplicate

# 2. Fine-tune on Colab (run colab_finetune.ipynb)
# Uses QLoRA — trains in ~6hrs on free T4 GPU

# 3. Export + import into Ollama
# See models/README.md for full GGUF export guide
```

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `PORT` | `5000` | Web server port |
| `HOST` | `0.0.0.0` | Web server host |
| `WANDB_API_KEY` | — | Enable W&B training logs |

---

## Tech Stack (100% Free)

| Layer | Technology |
|---|---|
| LLM Inference | Ollama (local) |
| Agent Framework | Custom Python ReAct |
| Web Server | Flask + Socket.IO |
| Binary Analysis | radare2, pwntools, angr |
| Decompilation | Ghidra headless |
| Crypto | z3, pycryptodome, gmpy2 |
| Web Exploit | requests, playwright |
| Forensics | binwalk, steghide, scapy |
| Fine-Tuning | unsloth + QLoRA + trl |
| Training GPU | Google Colab T4 (free) |

---

## License

MIT — use freely, contribute back.
