"""
training/train.py
Fine-tune deepseek-coder on CTF challenge-solution pairs using LoRA / QLoRA.

Run from project root:
    python -m training.train

Hardware paths:
- NVIDIA GPU + bitsandbytes installed → 4-bit QLoRA (best for 6-12 GB VRAM)
- NVIDIA GPU without bitsandbytes     → fp16 LoRA (works on Windows native)
- CPU only                            → refuses with a helpful message
"""

import os
import sys
import yaml
from pathlib import Path

# Make sure project root is importable when run as `python -m training.train`
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def load_config():
    with open(ROOT / "config.yaml", "r") as f:
        return yaml.safe_load(f)


def _detect_hardware() -> dict:
    """Detect CUDA + bitsandbytes availability up-front so we can pick a path."""
    info = {"cuda": False, "bnb": False, "bf16": False, "device_name": "cpu"}
    try:
        import torch
        if torch.cuda.is_available():
            info["cuda"] = True
            info["device_name"] = torch.cuda.get_device_name(0)
            info["bf16"] = bool(getattr(torch.cuda, "is_bf16_supported", lambda: False)())
    except ImportError:
        pass

    try:
        import bitsandbytes  # noqa: F401
        info["bnb"] = True
    except Exception:
        info["bnb"] = False

    return info


def prepare_dataset(raw_dir: str, processed_dir: str):
    if os.path.exists(os.path.join(processed_dir, "dataset_info.json")):
        print("Dataset already prepared.")
        return

    os.makedirs(processed_dir, exist_ok=True)

    examples = []
    for root, _dirs, files in os.walk(raw_dir):
        for fname in files:
            path = os.path.join(root, fname)
            with open(path, "r", errors="replace") as f:
                content = f.read()

            parts = content.split("\n---\n", 1)
            if len(parts) == 2:
                challenge, solution = parts
            else:
                challenge, solution = content, ""

            if challenge.strip() and solution.strip():
                examples.append({
                    "instruction": challenge.strip(),
                    "response": solution.strip(),
                })

    from datasets import Dataset
    ds = Dataset.from_list(examples)
    ds.save_to_disk(processed_dir)
    print(f"Prepared {len(examples)} examples → {processed_dir}")


def format_prompt(example):
    prompt = (
        "<|user|>\n"
        f"CTF Challenge:\n{example['instruction']}\n"
        "<|assistant|>\n"
        f"{example['response']}\n"
    )
    return {"text": prompt}


def train():
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, TrainingArguments, DataCollatorForSeq2Seq
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from trl import SFTTrainer
    from datasets import load_from_disk

    full_cfg = load_config()
    cfg = full_cfg.get("training", {})

    raw_dir = cfg.get("raw_data_dir", "data/raw")
    processed_dir = cfg.get("processed_dir", "data/processed")
    base_model = cfg.get("base_model", "deepseek-ai/deepseek-coder-6.7b-instruct")
    output_dir = cfg.get("output_dir", "models/ctf-solver-lora")
    quant_pref = str(cfg.get("quantization", "auto")).lower()

    hw = _detect_hardware()
    print(f"[hw] CUDA={hw['cuda']} ({hw['device_name']})  bitsandbytes={hw['bnb']}  bf16={hw['bf16']}")

    if not hw["cuda"]:
        raise RuntimeError(
            "Fine-tuning requires an NVIDIA GPU. No CUDA device detected.\n"
            "Options:\n"
            "  • Use Google Colab (free T4): training/colab_finetune.ipynb\n"
            "  • Install CUDA-enabled torch:  pip install torch --index-url "
            "https://download.pytorch.org/whl/cu121"
        )

    # Pick quantization path -------------------------------------------------
    use_4bit = False
    if quant_pref == "4bit":
        if not hw["bnb"]:
            raise RuntimeError(
                "quantization: 4bit requested but bitsandbytes is not installed.\n"
                "Install it (Linux/WSL/Colab: pip install bitsandbytes)\n"
                "or set training.quantization to 'fp16' / 'auto' in config.yaml."
            )
        use_4bit = True
    elif quant_pref == "fp16":
        use_4bit = False
    else:  # auto
        use_4bit = hw["bnb"]

    print(f"[hw] quantization path: {'4-bit (QLoRA)' if use_4bit else 'fp16 (LoRA)'}")

    prepare_dataset(raw_dir, processed_dir)
    os.makedirs(output_dir, exist_ok=True)

    print(f"[load] base model: {base_model}")
    load_kwargs = {
        "torch_dtype": torch.bfloat16 if hw["bf16"] else torch.float16,
        "device_map": "auto",
    }
    if use_4bit:
        load_kwargs["load_in_4bit"] = True

    model = AutoModelForCausalLM.from_pretrained(base_model, **load_kwargs)

    if use_4bit:
        model = prepare_model_for_kbit_training(model)

    lora_cfg = LoraConfig(
        r=cfg.get("lora_r", 64),
        lora_alpha=cfg.get("lora_alpha", 128),
        lora_dropout=cfg.get("lora_dropout", 0.05),
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=cfg.get(
            "target_modules",
            ["q_proj", "k_proj", "v_proj", "o_proj"],
        ),
    )
    model = get_peft_model(model, lora_cfg)
    model.print_trainable_parameters()

    tokenizer = AutoTokenizer.from_pretrained(base_model, trust_remote_code=True)
    tokenizer.pad_token = tokenizer.eos_token

    ds = load_from_disk(processed_dir)
    ds = ds.map(format_prompt, remove_columns=["instruction", "response"])

    # Optimizer choice depends on bitsandbytes availability
    optim = "paged_adamw_8bit" if hw["bnb"] else "adamw_torch"

    trainer = SFTTrainer(
        model=model,
        train_dataset=ds,
        data_collator=DataCollatorForSeq2Seq(tokenizer, model=model, padding=True),
        args=TrainingArguments(
            output_dir=output_dir,
            num_train_epochs=cfg.get("epochs", 3),
            per_device_train_batch_size=cfg.get("batch_size", 2),
            gradient_accumulation_steps=cfg.get("gradient_accumulation", 4),
            learning_rate=cfg.get("learning_rate", 2e-4),
            logging_steps=cfg.get("logging_steps", 10),
            save_steps=cfg.get("save_steps", 100),
            fp16=not hw["bf16"],
            bf16=hw["bf16"],
            optim=optim,
            report_to=cfg.get("report_to", "none"),
        ),
        max_seq_length=cfg.get("max_seq_length", 4096),
    )

    print("[train] starting...")
    trainer.train()

    print(f"[save] {output_dir}")
    trainer.save_model(output_dir)
    tokenizer.save_pretrained(output_dir)


if __name__ == "__main__":
    train()
