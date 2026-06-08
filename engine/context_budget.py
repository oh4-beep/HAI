"""Context window budget — HAI_MAX_CONTEXT for project/session assembly."""

from __future__ import annotations

import os

# User-facing session budget (2M tokens for multi-file project context assembly).
DEFAULT_MAX_CONTEXT = 2_000_000
# Actual transformer input limit for the loaded coder model.
DEFAULT_MODEL_MAX_INPUT = 32_768


def max_context_tokens() -> int:
    return int(os.environ.get("HAI_MAX_CONTEXT", str(DEFAULT_MAX_CONTEXT)))


def max_model_input_tokens() -> int:
    return int(os.environ.get("HAI_MODEL_MAX_INPUT", str(DEFAULT_MODEL_MAX_INPUT)))


def effective_input_limit() -> int:
    """Tokens passed to tokenizer truncation (budget capped by model)."""
    return min(max_context_tokens(), max_model_input_tokens())
