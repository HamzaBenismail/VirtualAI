from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tomllib


@dataclass(slots=True)
class ModelConfig:
    vocab_size: int
    tokenizer_vocab_size: int
    context_length: int
    embedding_dim: int
    num_layers: int
    num_heads: int
    dropout: float


@dataclass(slots=True)
class TrainConfig:
    batch_size: int
    max_steps: int
    learning_rate: float
    weight_decay: float
    eval_interval: int
    checkpoint_path: str


@dataclass(slots=True)
class DataConfig:
    seed_corpus_path: str
    sequence_length: int


@dataclass(slots=True)
class TinyCoreConfig:
    model: ModelConfig
    train: TrainConfig
    data: DataConfig


def load_config(path: str | Path) -> TinyCoreConfig:
    raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    return TinyCoreConfig(
        model=ModelConfig(**raw["model"]),
        train=TrainConfig(**raw["train"]),
        data=DataConfig(**raw["data"]),
    )
