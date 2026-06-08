"""Pytest fixtures — use stub inference in tests (no MLX model load)."""

from __future__ import annotations

import os

import pytest


@pytest.fixture(autouse=True)
def stub_inference() -> None:
    """Force stub mode during tests for speed and no GPU/MLX dependency."""
    os.environ["HAI_INFERENCE"] = "stub"
    yield
    os.environ.pop("HAI_INFERENCE", None)
