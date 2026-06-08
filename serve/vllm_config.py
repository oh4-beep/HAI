"""vLLM engine configuration with EAGLE speculative decoding heads."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

DEFAULT_EAGLE_CONFIG = Path("checkpoints/eagle_heads/eagle_config.json")


@dataclass(frozen=True)
class VLLMEngineConfig:
    """Configuration for vLLM specialist serving."""

    model: str
    host: str = "localhost"
    port: int = 8000
    max_model_len: int = 4096
    gpu_memory_utilization: float = 0.85
    tensor_parallel_size: int = 1
    enable_eagle: bool = False
    eagle_heads_path: str | None = None
    draft_tokens: int = 4
    trust_remote_code: bool = True


def load_eagle_config(path: Path = DEFAULT_EAGLE_CONFIG) -> dict[str, object] | None:
    """Load EAGLE head configuration if available."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to load EAGLE config: {}", exc)
        return None


def build_engine_config(
    specialist: str = "fixer",
    enable_eagle: bool = True,
) -> VLLMEngineConfig:
    """Build vLLM config for a specialist model."""
    env_map = {
        "fixer": "HAI_FIXER_CHECKPOINT",
        "builder": "HAI_BUILDER_CHECKPOINT",
        "refactor": "HAI_REFACTOR_CHECKPOINT",
        "reviewer": "HAI_REVIEWER_CHECKPOINT",
        "docwriter": "HAI_DOCWRITER_CHECKPOINT",
    }

    env_key = env_map.get(specialist, "HAI_FIXER_CHECKPOINT")
    model = os.environ.get(env_key, "Qwen/Qwen2.5-Coder-3B-Instruct")

    eagle_cfg = load_eagle_config() if enable_eagle else None
    eagle_path = None
    draft_tokens = 4

    if eagle_cfg:
        eagle_path = str(DEFAULT_EAGLE_CONFIG.parent / "eagle_heads.pt")
        draft_tokens = int(eagle_cfg.get("draft_tokens", 4))
        logger.info("EAGLE speculative decoding enabled ({} draft tokens)", draft_tokens)

    return VLLMEngineConfig(
        model=model,
        host=os.environ.get("VLLM_HOST", "localhost"),
        port=int(os.environ.get("VLLM_PORT", "8000")),
        enable_eagle=eagle_cfg is not None,
        eagle_heads_path=eagle_path,
        draft_tokens=draft_tokens,
    )


def to_engine_args(config: VLLMEngineConfig) -> dict[str, object]:
    """Convert config to vLLM AsyncEngineArgs kwargs.

    TODO: Wire EAGLE heads into vLLM speculative decoding when
    upstream vLLM EAGLE-3 support is available for custom heads.
    """
    args: dict[str, object] = {
        "model": config.model,
        "max_model_len": config.max_model_len,
        "gpu_memory_utilization": config.gpu_memory_utilization,
        "tensor_parallel_size": config.tensor_parallel_size,
        "trust_remote_code": config.trust_remote_code,
    }

    if config.enable_eagle and config.eagle_heads_path:
        # DESIGN DECISION: Store EAGLE config for custom inference loop.
        # Native vLLM EAGLE integration requires model-specific setup.
        args["speculative_model"] = config.eagle_heads_path
        logger.debug("EAGLE heads path configured: {}", config.eagle_heads_path)

    return args
