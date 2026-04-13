from __future__ import annotations

import argparse
import json
from pathlib import Path

from tiny_core.config import load_config
from tiny_core.model import ThinCoreGPT, require_torch

require_torch()

import torch
from torch import nn


def load_seed_text(path: Path) -> str:
    lines = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        payload = json.loads(raw_line)
        lines.append(payload["text"])
    return "\n".join(lines)


def encode_text(text: str, context_length: int) -> torch.Tensor:
    encoded = list(text.encode("utf-8"))
    if len(encoded) < context_length + 1:
        encoded = encoded * ((context_length + 1) // max(len(encoded), 1) + 1)
    return torch.tensor(encoded[: context_length + 1], dtype=torch.long)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--config",
        default="research/tiny-core/configs/tiny_core.toml",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    corpus_path = Path(config.data.seed_corpus_path)
    text = load_seed_text(corpus_path)

    model = ThinCoreGPT(config.model)
    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=config.train.learning_rate,
        weight_decay=config.train.weight_decay,
    )
    criterion = nn.CrossEntropyLoss()
    sample = encode_text(text, config.data.sequence_length)
    inputs = sample[:-1].unsqueeze(0).repeat(config.train.batch_size, 1)
    targets = sample[1:].unsqueeze(0).repeat(config.train.batch_size, 1)

    model.train()
    for step in range(1, config.train.max_steps + 1):
        logits = model(inputs)
        loss = criterion(logits.reshape(-1, logits.size(-1)), targets.reshape(-1))
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()

        if step % config.train.eval_interval == 0 or step == 1:
            print(f"step={step} loss={loss.item():.4f}")

    checkpoint_path = Path(config.train.checkpoint_path)
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"model_state": model.state_dict(), "config": config}, checkpoint_path)
    print(f"saved checkpoint to {checkpoint_path}")


if __name__ == "__main__":
    main()
