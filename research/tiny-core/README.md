# Tiny Core Research Track

This folder holds the experimental path for a very small causal model trained from zero weights. It is intentionally separate from the practical assistant runtime, because the practical track should stay usable even if the research model remains weak.

## Goals

- Train a small causal model on structured local data only.
- Measure formatting, retrieved-memory recall, and tool-choice classification.
- Keep the experiment lightweight enough to iterate on a consumer GPU.

## Current Shape

- `configs/tiny_core.toml`: model, optimizer, and dataset settings.
- `data/seed_traces.jsonl`: tiny synthetic seed corpus with dialogue/tool traces.
- `tiny_core/model.py`: a compact GPT-style transformer.
- `train.py`: smoke-train loop with byte-level fallback tokenization.
- `evaluate.py`: scripted evaluation harness.

## Notes

- The config keeps a `tokenizer_vocab_size` target of `8192`, but the current scripts use a byte-level fallback until a proper tokenizer-training step is added.
- Install PyTorch before running the training scripts:

```powershell
pip install -r research/tiny-core/requirements.txt
```

- Smoke-train with:

```powershell
python research/tiny-core/train.py --config research/tiny-core/configs/tiny_core.toml
```

- Run scripted evaluation with:

```powershell
python research/tiny-core/evaluate.py --config research/tiny-core/configs/tiny_core.toml
```
