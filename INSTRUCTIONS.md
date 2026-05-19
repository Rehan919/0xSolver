# Running 0xSolver on a New PC

Follow these instructions to set up 0xSolver on a new machine.

## 1. Prerequisites
- **Install Python (3.10+)**: Download from [python.org](https://www.python.org/downloads/). **CRITICAL:** Make sure you check the box that says "Add Python to PATH" during installation.
- **Install Ollama**: Download from [ollama.com](https://ollama.com/download) and install it. (If your new PC has an NVIDIA GPU, Ollama will automatically use it for massive speedups!).

## 2. Download the Code
Open a terminal (Command Prompt or PowerShell) on the new PC and clone the repository:
```powershell
git clone https://github.com/YOUR_USERNAME/0xSolver.git
cd 0xSolver
```
*(Replace `YOUR_USERNAME` with your actual GitHub username)*

## 3. Setup the Python Environment
Run these commands inside the `0xSolver` folder to install all dependencies:
```powershell
# Create a virtual environment
python -m venv venv

# Activate the virtual environment
.\venv\Scripts\activate

# Install the Python packages
pip install -r requirements.txt

# Install the headless browsers for web challenges
playwright install chromium
```

## 4. Prepare the AI Models
Start Ollama (if it's not already running in your system tray), then pull the required models:
```powershell
ollama pull deepseek-coder:6.7b
ollama pull deepseek-coder:1.3b
```

## 5. Verify & Run!
Check that the system detects everything correctly (especially the GPU if you have one):
```powershell
python app.py check
```

Finally, start the web server:
```powershell
python app.py serve
```

Open your browser and navigate to **http://localhost:5000**. The app will be ready to solve CTFs!
