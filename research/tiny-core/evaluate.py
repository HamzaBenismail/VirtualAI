from __future__ import annotations

import argparse
import json
from pathlib import Path

from tiny_core.config import load_config
from tiny_core.model import ThinCoreGPT, require_torch

require_torch()

import torch


def load_tasks(path: Path) -> list[dict]:
    tasks = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        tasks.append(json.loads(raw_line))
    return tasks


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--config",
        default="research/tiny-core/configs/tiny_core.toml",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    tasks = load_tasks(Path(config.data.seed_corpus_path))
    model = ThinCoreGPT(config.model)

    checkpoint_path = Path(config.train.checkpoint_path)
    if checkpoint_path.exists():
        state = torch.load(checkpoint_path, map_location="cpu")
        model.load_state_dict(state["model_state"])
        print(f"loaded checkpoint from {checkpoint_path}")
    else:
        print("no checkpoint found, evaluating architecture readiness only")

    print("scripted evaluation scenarios")
    for task in tasks:
        print(f"- {task['task']}: {task['text'][:120]}")

    print(
        f"model summary: vocab={config.model.vocab_size}, "
        f"target_tokenizer={config.model.tokenizer_vocab_size}, "
        f"context={config.model.context_length}, "
        f"layers={config.model.num_layers}"
    )


if __name__ == "__main__":
    main()
