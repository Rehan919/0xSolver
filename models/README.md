# Models Directory

Place fine-tuned model files here after training.

## After fine-tuning on Colab

### Step 1: Export from Colab
```python
# In colab_finetune.ipynb — run the export cell:
model.save_pretrained("ctf-solver-lora")
tokenizer.save_pretrained("ctf-solver-lora")
# Then zip and download, or push to HuggingFace Hub
```

### Step 2: Convert to GGUF (for Ollama)
```bash
# On your local machine (Linux/WSL):
git clone https://github.com/ggerganov/llama.cpp
cd llama.cpp && make

# Merge LoRA into base model first:
python -c "
from peft import AutoPeftModelForCausalLM
model = AutoPeftModelForCausalLM.from_pretrained('models/ctf-solver-lora')
merged = model.merge_and_unload()
merged.save_pretrained('models/ctf-solver-merged')
"

# Convert to GGUF:
python llama.cpp/convert.py models/ctf-solver-merged --outtype f16 --outfile models/ctf-solver.gguf

# Quantize to Q4 (for CPU / low RAM):
./llama.cpp/quantize models/ctf-solver.gguf models/ctf-solver-q4.gguf q4_k_m
```

### Step 3: Import into Ollama
Create a `Modelfile` in this directory:
```
FROM ./ctf-solver-q4.gguf
PARAMETER temperature 0.2
PARAMETER num_ctx 8192
SYSTEM "You are 0xSolver, an elite CTF security researcher. You solve CTF challenges autonomously using the ReAct reasoning format."
```

Then:
```bash
ollama create 0xsolver -f models/Modelfile
ollama run 0xsolver
```

### Step 4: Update config.yaml
```yaml
model:
  primary: 0xsolver
  fallback: deepseek-coder:1.3b
```

## Directory Layout (after setup)
```
models/
├── ctf-solver-lora/      # Raw LoRA adapter weights (from Colab)
├── ctf-solver-merged/    # Merged full model weights
├── ctf-solver.gguf       # Full precision GGUF
├── ctf-solver-q4.gguf    # Quantized GGUF for CPU inference
└── Modelfile             # Ollama model definition
```
