#!/bin/bash
set -e

echo "========================================"
echo "       0xSolver - Setup (Linux/Mac)"
echo "========================================"
echo

# Check Python
if ! command -v python3 &>/dev/null; then
    echo "[ERROR] Python 3 not found. Install: sudo apt install python3 python3-pip python3-venv"
    exit 1
fi

PYVER=$(python3 --version | cut -d' ' -f2)
echo "[OK] Python $PYVER"

# GPU detection (NVIDIA on Linux, Apple Metal on macOS)
HAS_GPU=0
GPU_KIND=""
GPU_NAME=""
GPU_VRAM=""

if command -v nvidia-smi &>/dev/null; then
    if nvidia-smi >/dev/null 2>&1; then
        GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -n1)
        GPU_VRAM=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -n1)
        if [ -n "$GPU_NAME" ]; then
            HAS_GPU=1
            GPU_KIND="nvidia"
            echo "[OK] NVIDIA GPU detected: $GPU_NAME (VRAM ~${GPU_VRAM} MB)"
        fi
    fi
fi

if [ "$HAS_GPU" -eq 0 ] && [ "$(uname)" = "Darwin" ]; then
    # Apple Silicon (M1/M2/M3) — Ollama uses Metal automatically
    if sysctl -n machdep.cpu.brand_string 2>/dev/null | grep -qi "Apple"; then
        HAS_GPU=1
        GPU_KIND="metal"
        GPU_NAME="Apple Silicon (Metal)"
        echo "[OK] Apple Silicon detected — Ollama will use Metal GPU"
    fi
fi

if [ "$HAS_GPU" -eq 0 ]; then
    echo "[--] No GPU detected — will run on CPU"
fi

# Create virtual environment
if [ ! -d "venv" ]; then
    echo "[*] Creating virtual environment..."
    python3 -m venv venv
fi
source venv/bin/activate

# Install dependencies
echo "[*] Installing Python dependencies..."
pip install -r requirements.txt --quiet
echo "[OK] Dependencies installed"

# GPU-only Python deps for local fine-tuning
if [ "$HAS_GPU" -eq 1 ] && [ "$GPU_KIND" = "nvidia" ]; then
    echo "[*] Installing CUDA PyTorch + bitsandbytes (for local training)..."
    pip install --quiet torch --index-url https://download.pytorch.org/whl/cu121 \
        || echo "[SKIP] CUDA torch (install manually if needed)"
    pip install --quiet bitsandbytes \
        && echo "[OK] bitsandbytes (4-bit training enabled)" \
        || echo "[SKIP] bitsandbytes (training will use fp16)"
fi

# Install Playwright browsers
echo "[*] Installing Playwright browsers..."
playwright install chromium --with-deps 2>/dev/null || echo "[SKIP] Playwright optional"

# Check/Install Ollama
if ! command -v ollama &>/dev/null; then
    echo
    echo "[!] Ollama not found. Installing..."
    curl -fsSL https://ollama.com/install.sh | sh
fi

if command -v ollama &>/dev/null; then
    echo "[OK] Ollama found"
    if [ "$HAS_GPU" -eq 1 ]; then
        echo "[*] GPU detected — pulling primary model deepseek-coder:6.7b (~4GB)..."
        ollama pull deepseek-coder:6.7b
        echo "[*] Pulling fast fallback deepseek-coder:1.3b (~800MB)..."
        ollama pull deepseek-coder:1.3b
    else
        echo "[*] CPU mode — pulling lightweight deepseek-coder:1.3b (~800MB)..."
        ollama pull deepseek-coder:1.3b
        echo "[?] Pull deepseek-coder:6.7b manually if you have >=8GB RAM:"
        echo "      ollama pull deepseek-coder:6.7b"
    fi
fi

# Create data directories
mkdir -p data/raw data/processed data/eval data/uploads models

# Install optional system tools
echo
echo "[*] Checking optional tools..."
for tool in binwalk steghide exiftool strings objdump; do
    if command -v $tool &>/dev/null; then
        echo "  [OK] $tool"
    else
        echo "  [--] $tool (optional, install for full functionality)"
    fi
done

echo
echo "========================================"
echo "       Setup Complete!"
echo "========================================"
echo
if [ "$HAS_GPU" -eq 1 ]; then
    echo "GPU: $GPU_NAME will accelerate inference automatically."
    echo "Tune offload in config.yaml under the [gpu] section."
else
    echo "CPU mode active. Set 'gpu.mode: gpu' in config.yaml after"
    echo "installing CUDA + a GPU-enabled Ollama build."
fi
echo
echo "Usage:"
echo "  CLI:    python app.py solve \"challenge text\""
echo "  Web:    python app.py serve"
echo "  Check:  python app.py check    (shows GPU/VRAM status)"
echo "  Open:   http://localhost:5000"
