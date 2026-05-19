"""Training package — data collection, formatting, validation, and fine-tuning."""
from training.train import train
from training.eval import evaluate

__all__ = ["train", "evaluate"]
