"""PyTorch/XAI end-to-end pipeline integration test (runs in Phase-2 GPU/PyTorch environments)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")


def test_unified_binary_model_factory_and_focal_loss_forward_backward() -> None:
    from bc_xai.models.factory import build_model_bundle
    from bc_xai.train.trainer import BinaryFocalLoss

    x = torch.randn(2, 3, 256, 256)
    y = torch.tensor([[1.0], [0.0]])
    loss_fn = BinaryFocalLoss(alpha=0.25, gamma=2.0)

    for cid in ("MC0002", "MC0005", "MC0009"):
        mdl, spec, tlayer, rfn = build_model_bundle(cid, pretrained=False)
        out = mdl(x)
        assert out.shape == (2, 1)
        loss = loss_fn(out, y)
        assert torch.isfinite(loss)
        loss.backward()
        assert tlayer is not None
        if cid == "MC0009":
            assert rfn is not None
