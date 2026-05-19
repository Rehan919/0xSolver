@echo off
title 0xSolver Setup - Windows
color 0A
echo.
echo  +--------------------------------------+
echo  ^|     0xSolver - Windows Setup         ^|
echo  +--------------------------------------+
echo.

:: -- Python check ------------------------------------------------------------
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo  [ERROR] Python not found.
    echo          Install Python 3.10+ from https://python.org
    pause ^& exit /b 1
)
for /f "tokens=2 delims= " %%v in ('python --version') do set PYVER=%%v
echo  [OK] Python %PYVER%

:: -- GPU detection (NVIDIA) --------------------------------------------------
set HAS_GPU=0
set GPU_NAME=
set GPU_VRAM=0
nvidia-smi >nul 2>&1
if %errorlevel% equ 0 (
    for /f "tokens=*" %%g in ('nvidia-smi --query-gpu^=name --format^=csv,noheader 2^>nul') do set GPU_NAME=%%g
    for /f "tokens=*" %%g in ('nvidia-smi --query-gpu^=memory.total --format^=csv,noheader,nounits 2^>nul') do set GPU_VRAM=%%g
    if defined GPU_NAME (
        set HAS_GPU=1
        echo  [OK] GPU detected: %GPU_NAME% ^(VRAM ~%GPU_VRAM% MB^)
    )
)
if %HAS_GPU% equ 0 (
    echo  [--] No NVIDIA GPU detected - will run on CPU
)

:: -- Virtual environment -----------------------------------------------------
if not exist "venv" (
    echo  [*] Creating virtual environment...
    python -m venv venv
)
call venv\Scripts\activate.bat
echo  [OK] venv activated

:: -- Core dependencies -------------------------------------------------------
echo  [*] Installing Python dependencies...
pip install --upgrade pip --quiet
pip install flask flask-socketio eventlet requests pyyaml click rich colorama tqdm ollama --quiet
if %errorlevel% neq 0 (
    echo  [ERROR] Core install failed. Check your internet connection.
    pause ^& exit /b 1
)
echo  [OK] Core dependencies installed

:: -- Optional heavy deps -----------------------------------------------------
echo  [*] Installing optional tool dependencies...
pip install pycryptodome z3-solver sympy Pillow scapy requests beautifulsoup4 lxml --quiet
echo  [OK] Crypto/forensics tools installed

:: -- pwntools (may fail on Windows, that's OK) -------------------------------
pip install pwntools --quiet >nul 2>&1 && echo  [OK] pwntools || echo  [SKIP] pwntools (optional, install in WSL for full support)

:: -- Playwright --------------------------------------------------------------
pip install playwright --quiet >nul 2>&1
playwright install chromium --with-deps >nul 2>&1 && echo  [OK] Playwright Chromium || echo  [SKIP] Playwright (optional)

:: -- GPU-only Python deps (PyTorch CUDA, bitsandbytes) -----------------------
if %HAS_GPU% equ 1 (
    echo.
    echo  [*] Installing CUDA-enabled PyTorch ^(for local fine-tuning^)...
    pip install --quiet torch --index-url https://download.pytorch.org/whl/cu121 || echo  [SKIP] CUDA torch ^(install manually if needed^)
    echo  [*] Installing bitsandbytes ^(Windows wheel, optional - 4-bit training^)...
    pip install --quiet bitsandbytes >nul 2>&1 && echo  [OK] bitsandbytes || echo  [SKIP] bitsandbytes ^(falls back to fp16 training^)
)

:: -- Ollama check ------------------------------------------------------------
echo.
ollama --version >nul 2>&1
if %errorlevel% neq 0 (
    echo  [!] Ollama not found.
    echo      1. Download: https://ollama.com/download/windows
    echo      2. Install and restart this script
    echo      3. OR manually run: ollama pull deepseek-coder:6.7b
) else (
    echo  [OK] Ollama found
    if %HAS_GPU% equ 1 (
        echo  [*] GPU detected - pulling primary model deepseek-coder:6.7b ^(~4GB, fits in 6GB VRAM^)...
        ollama pull deepseek-coder:6.7b
        echo  [*] Pulling fast fallback deepseek-coder:1.3b ^(~800MB^)...
        ollama pull deepseek-coder:1.3b
    ) else (
        echo  [*] CPU mode - pulling lightweight deepseek-coder:1.3b ^(~800MB^)...
        ollama pull deepseek-coder:1.3b
        echo  [?] Skipping deepseek-coder:6.7b on CPU. Pull manually if you have ^>=8GB RAM:
        echo        ollama pull deepseek-coder:6.7b
    )
    echo  [OK] Models ready
)

:: -- Data directories --------------------------------------------------------
if not exist "data\raw"       mkdir data\raw
if not exist "data\processed" mkdir data\processed
if not exist "data\eval"      mkdir data\eval
if not exist "data\uploads"   mkdir data\uploads
if not exist "models"         mkdir models
echo  [OK] Directories created

:: -- Done --------------------------------------------------------------------
echo.
echo  +--------------------------------------+
echo  ^|           Setup Complete!            ^|
echo  +--------------------------------------+
echo.
if %HAS_GPU% equ 1 (
    echo  GPU: %GPU_NAME% will accelerate inference automatically.
    echo  Tune offload in config.yaml under the [gpu] section.
) else (
    echo  CPU mode active. Set [gpu] mode: gpu in config.yaml after installing
    echo  CUDA + an NVIDIA-enabled Ollama build.
)
echo.
echo  Usage:
echo    Web UI:  python app.py serve
echo             -^> Open http://localhost:5000
echo.
echo    CLI:     python app.py solve "RSA challenge..."
echo             python app.py solve --file challenge.bin
echo             python app.py solve --url http://chall.ctf.io:9001 --category web
echo.
echo    Check:   python app.py check    ^(shows GPU/VRAM status^)
echo.
pause
