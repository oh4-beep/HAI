"""Apple Silicon inference via MLX — fast local generation on Mac."""

from __future__ import annotations

import asyncio
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING

from loguru import logger

if TYPE_CHECKING:
    from mlx_lm.models.cache import KVCache

# DESIGN DECISION: Qwen2.5-Coder-1.5B 4-bit via MLX — best speed/quality on Apple Silicon.
# Phi-3.5-mini loads reliably on MLX; Qwen MLX repos hit a transformers tokenizer bug.
DEFAULT_MLX_MODEL = "mlx-community/Phi-3.5-mini-instruct-4bit"
DEFAULT_ADAPTER = "checkpoints/hai-fixer-mlx"


@dataclass(frozen=True)
class MacInferenceConfig:
    """Generation settings tuned for code on Mac."""

    max_tokens: int = 384
    temperature: float = 0.05
    top_p: float = 0.9
    repetition_penalty: float = 1.05


def is_apple_silicon() -> bool:
    return sys.platform == "darwin"


def _resolve_model_path() -> str:
    return os.environ.get("HAI_MLX_MODEL", DEFAULT_MLX_MODEL)


def _resolve_adapter_path() -> str | None:
    """MLX LoRA only — ignore HuggingFace PEFT checkpoints."""
    for key in ("HAI_MLX_ADAPTER",):
        path = os.environ.get(key)
        if path and _is_mlx_adapter(path):
            return path
    if _is_mlx_adapter(DEFAULT_ADAPTER):
        return DEFAULT_ADAPTER
    return None


def _is_mlx_adapter(path: str) -> bool:
    if not os.path.isdir(path):
        return False
    cfg = os.path.join(path, "adapter_config.json")
    if not os.path.exists(cfg):
        return False
    try:
        import json

        data = json.loads(Path(path).joinpath("adapter_config.json").read_text(encoding="utf-8"))
        # HF PEFT checkpoints are not MLX adapters
        if data.get("peft_type") or data.get("base_model_name_or_path"):
            return False
        return True
    except (OSError, json.JSONDecodeError, ValueError):
        return False


class MLXInferenceEngine:
    """Singleton MLX model — load once, generate fast."""

    _instance: MLXInferenceEngine | None = None
    _lock = Lock()

    def __init__(self) -> None:
        self._model = None
        self._tokenizer = None
        self._loaded = False
        self._model_path = _resolve_model_path()
        self._adapter_path = _resolve_adapter_path()
        self._load_time_ms: float = 0.0

    @classmethod
    def get(cls) -> MLXInferenceEngine:
        with cls._lock:
            if cls._instance is None:
                cls._instance = MLXInferenceEngine()
            return cls._instance

    def load(self) -> None:
        """Load MLX model + optional LoRA adapter."""
        if self._loaded:
            return
        try:
            from mlx_lm import load

            start = time.perf_counter()
            logger.info(
                "Loading MLX model: {} (adapter: {})",
                self._model_path,
                self._adapter_path or "none",
            )
            self._model, self._tokenizer = load(
                self._model_path,
                adapter_path=self._adapter_path,
            )
            self._load_time_ms = (time.perf_counter() - start) * 1000
            self._loaded = True
            logger.info("MLX model ready in {:.0f}ms", self._load_time_ms)
        except ImportError as exc:
            logger.error("mlx-lm not installed: {}. Run: uv sync --extra mac", exc)
            raise
        except Exception as exc:
            logger.error("MLX load failed: {}", exc)
            raise

    @property
    def is_ready(self) -> bool:
        return self._loaded

    def generate_sync(self, prompt: str, config: MacInferenceConfig | None = None) -> str:
        """Synchronous generation (call via asyncio.to_thread)."""
        from mlx_lm import generate

        self.load()
        cfg = config or MacInferenceConfig()

        assert self._model is not None and self._tokenizer is not None

        # mlx_lm generate API
        kwargs: dict[str, object] = {
            "max_tokens": cfg.max_tokens,
            "temp": cfg.temperature,
            "top_p": cfg.top_p,
            "repetition_penalty": cfg.repetition_penalty,
            "verbose": False,
        }

        try:
            output: str = generate(
                self._model,
                self._tokenizer,
                prompt=prompt,
                **kwargs,  # type: ignore[arg-type]
            )
        except TypeError:
            kwargs.pop("repetition_penalty", None)
            output = generate(
                self._model,
                self._tokenizer,
                prompt=prompt,
                **kwargs,  # type: ignore[arg-type]
            )

        # Trim at common leak markers
        for marker in ("<|fim_middle|>", "<|im_start|>", "<|im_end|>", "## Buggy"):
            if marker in output:
                output = output.split(marker, 1)[0]

        return output.strip()

    async def generate(self, prompt: str, config: MacInferenceConfig | None = None) -> str:
        """Async wrapper — MLX runs in thread pool to avoid blocking event loop."""
        return await asyncio.to_thread(self.generate_sync, prompt, config)

    def prewarm(self) -> None:
        """Load model weights into memory before first user request."""
        self.load()


def mlx_available() -> bool:
    """Check if MLX inference can run on this machine."""
    if not is_apple_silicon():
        return False
    if os.environ.get("HAI_INFERENCE", "").lower() == "stub":
        return False
    try:
        import mlx_lm  # noqa: F401

        return True
    except ImportError:
        return False
