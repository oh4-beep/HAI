"""PyTorch MPS inference for Qwen2.5-Coder on Apple Silicon — best Mac coding quality."""

from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass
from threading import Lock

from loguru import logger

from engine.context_budget import effective_input_limit

DEFAULT_MODEL = "Qwen/Qwen2.5-Coder-1.5B-Instruct"
DEFAULT_ADAPTER = "checkpoints/hai-fixer-sft"


@dataclass(frozen=True)
class MPSInferenceConfig:
    max_new_tokens: int = 384
    temperature: float = 0.05
    top_p: float = 0.9
    do_sample: bool = True


class MPSInferenceEngine:
    """Qwen coder on Apple MPS — dual cache: base builder + fixer adapter, no reload."""

    _instances: dict[str, MPSInferenceEngine] = {}
    _lock = Lock()

    def __init__(self, *, use_fixer_adapter: bool = False) -> None:
        self._model = None
        self._tokenizer = None
        self._loaded = False
        self._model_id = os.environ.get("HAI_MPS_MODEL", DEFAULT_MODEL)
        self._use_fixer_adapter = use_fixer_adapter
        self._using_fixer_adapter = use_fixer_adapter
        self._adapter_path = self._resolve_adapter(use_fixer_adapter)

    @classmethod
    def get(cls, *, use_fixer_adapter: bool = False) -> MPSInferenceEngine:
        key = "fixer" if use_fixer_adapter else "base"
        with cls._lock:
            if key not in cls._instances:
                cls._instances[key] = MPSInferenceEngine(use_fixer_adapter=use_fixer_adapter)
            return cls._instances[key]

    @staticmethod
    def _resolve_adapter(use_fixer: bool) -> str | None:
        if not use_fixer:
            return None
        for key in ("HAI_FIXER_CHECKPOINT", "HAI_MPS_ADAPTER"):
            path = os.environ.get(key)
            if path and os.path.isdir(path):
                return path
        if os.path.isdir(DEFAULT_ADAPTER):
            return DEFAULT_ADAPTER
        return None

    def load(self) -> None:
        if self._loaded:
            return

        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        if not torch.backends.mps.is_available():
            raise RuntimeError("MPS not available on this Mac")

        start = time.perf_counter()
        logger.info("Loading MPS model: {} (adapter: {})", self._model_id, self._adapter_path)

        self._tokenizer = AutoTokenizer.from_pretrained(self._model_id, trust_remote_code=True)
        if self._tokenizer.pad_token is None:
            self._tokenizer.pad_token = self._tokenizer.eos_token

        self._model = AutoModelForCausalLM.from_pretrained(
            self._model_id,
            trust_remote_code=True,
            dtype=torch.float16,
        )

        if self._adapter_path:
            try:
                from peft import PeftModel

                self._model = PeftModel.from_pretrained(self._model, self._adapter_path)
                logger.info("Loaded LoRA adapter from {}", self._adapter_path)
            except Exception as exc:
                logger.warning("Could not load adapter {}: {}", self._adapter_path, exc)

        self._model.to("mps")
        self._model.eval()
        self._loaded = True
        logger.info("MPS model ready in {:.0f}ms", (time.perf_counter() - start) * 1000)

    def generate_sync(self, prompt: str, config: MPSInferenceConfig | None = None) -> str:
        import torch

        self.load()
        cfg = config or MPSInferenceConfig()

        assert self._model is not None and self._tokenizer is not None

        inputs = self._tokenizer(
            prompt,
            return_tensors="pt",
            truncation=True,
            max_length=effective_input_limit(),
        )
        inputs = {k: v.to("mps") for k, v in inputs.items()}

        with torch.no_grad():
            outputs = self._model.generate(
                **inputs,
                max_new_tokens=cfg.max_new_tokens,
                temperature=cfg.temperature if cfg.do_sample else None,
                top_p=cfg.top_p if cfg.do_sample else None,
                do_sample=cfg.do_sample,
                pad_token_id=self._tokenizer.pad_token_id,
                eos_token_id=self._tokenizer.eos_token_id,
            )

        new_tokens = outputs[0][inputs["input_ids"].shape[1] :]
        text = self._tokenizer.decode(new_tokens, skip_special_tokens=True).strip()

        for marker in ("<|fim_middle|>", "<|im_start|>", "<|im_end|>", "## Buggy"):
            if marker in text:
                text = text.split(marker, 1)[0]

        return text.strip()

    async def generate(self, prompt: str, config: MPSInferenceConfig | None = None) -> str:
        return await asyncio.to_thread(self.generate_sync, prompt, config)

    def prewarm(self) -> None:
        self.load()

    @classmethod
    def prewarm_all(cls) -> None:
        """Load base + fixer engines in parallel-ready cache."""
        cls.get(use_fixer_adapter=False).prewarm()
        if cls._resolve_adapter(True):
            cls.get(use_fixer_adapter=True).prewarm()


def mps_available() -> bool:
    if os.environ.get("HAI_INFERENCE", "").lower() == "stub":
        return False
    try:
        import torch

        return torch.backends.mps.is_available()
    except ImportError:
        return False
