#!/bin/bash
# training/run_training.sh
# One-command training pipeline

set -e

echo "=== 0xSolver Training Pipeline ==="

echo "[1/3] Processing data..."
python -m training.data_processing

echo "[2/3] Checking data..."
python -c "from datasets import load_from_disk; ds = load_from_disk('data/processed'); print(f'  {len(ds)} examples ready')" || echo "  No processed data yet"

echo "[3/3] Starting training..."
python -m training.train

echo ""
echo "=== Done! ==="
echo "Model saved to: models/ctf-solver-lora"
echo "Run eval: python -m training.eval"