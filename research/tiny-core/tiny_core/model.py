from __future__ import annotations

try:
    import torch
    from torch import nn
except ImportError:  # pragma: no cover - import guard for environments without torch
    torch = None
    nn = None

from .config import ModelConfig


if nn is not None:

    class TransformerBlock(nn.Module):
        def __init__(self, config: ModelConfig) -> None:
            super().__init__()
            self.norm_1 = nn.LayerNorm(config.embedding_dim)
            self.attention = nn.MultiheadAttention(
                embed_dim=config.embedding_dim,
                num_heads=config.num_heads,
                dropout=config.dropout,
                batch_first=True,
            )
            self.norm_2 = nn.LayerNorm(config.embedding_dim)
            self.mlp = nn.Sequential(
                nn.Linear(config.embedding_dim, config.embedding_dim * 4),
                nn.GELU(),
                nn.Dropout(config.dropout),
                nn.Linear(config.embedding_dim * 4, config.embedding_dim),
            )

        def forward(self, x, attn_mask):  # type: ignore[no-untyped-def]
            residual = x
            x = self.norm_1(x)
            attended, _ = self.attention(
                x, x, x, attn_mask=attn_mask, need_weights=False
            )
            x = residual + attended
            x = x + self.mlp(self.norm_2(x))
            return x

    class ThinCoreGPT(nn.Module):
        def __init__(self, config: ModelConfig) -> None:
            super().__init__()
            self.config = config
            self.token_embedding = nn.Embedding(config.vocab_size, config.embedding_dim)
            self.position_embedding = nn.Embedding(config.context_length, config.embedding_dim)
            self.dropout = nn.Dropout(config.dropout)
            self.blocks = nn.ModuleList(
                TransformerBlock(config) for _ in range(config.num_layers)
            )
            self.norm = nn.LayerNorm(config.embedding_dim)
            self.head = nn.Linear(config.embedding_dim, config.vocab_size, bias=False)

        def forward(self, tokens):  # type: ignore[no-untyped-def]
            _, sequence_length = tokens.shape
            positions = torch.arange(sequence_length, device=tokens.device)
            x = self.token_embedding(tokens) + self.position_embedding(positions)[None, :, :]
            x = self.dropout(x)

            attn_mask = torch.full(
                (sequence_length, sequence_length),
                float("-inf"),
                device=tokens.device,
            )
            attn_mask = torch.triu(attn_mask, diagonal=1)

            for block in self.blocks:
                x = block(x, attn_mask)

            x = self.norm(x)
            return self.head(x)

else:

    class ThinCoreGPT:  # pragma: no cover - import guard path
        def __init__(self, config: ModelConfig) -> None:
            require_torch()


def require_torch() -> None:
    if torch is None or nn is None:
        raise SystemExit(
            "PyTorch is not installed. Install research/tiny-core/requirements.txt first."
        )
