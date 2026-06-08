"""Canonical Qwen ChatML formatting — the single source of truth for prompt turns.

Qwen2.5-Coder (base instruct model and our LoRA specialists) is trained on the
ChatML layout where every turn is terminated by ``<|im_end|>``:

    <|im_start|>system
    {system}<|im_end|>
    <|im_start|>user
    {user}<|im_end|>
    <|im_start|>assistant
    {assistant}<|im_end|>

Hand-built prompts that omit the ``<|im_end|>`` terminators make the model see a
single run-on turn, which weakens stopping and degrades code quality. Both
inference (engine.specialists) and training (train.sft / train.sft_mac /
train.mlx_lora / train.rlvr) MUST build prompts through these helpers so the two
sides can never drift out of sync.
"""

from __future__ import annotations

from collections.abc import Iterable

IM_START = "<|im_start|>"
IM_END = "<|im_end|>"


def turn(role: str, content: str) -> str:
    """Render one completed ChatML turn, terminator included."""
    return f"{IM_START}{role}\n{content}{IM_END}\n"


def chat_prompt(system: str, user: str) -> str:
    """Build an inference prompt: system + user turns, then an open assistant turn.

    The assistant turn is intentionally left open (no content, no terminator) so
    the model generates the completion.
    """
    return turn("system", system) + turn("user", user) + f"{IM_START}assistant\n"


def chat_example(system: str, user: str, assistant: str) -> str:
    """Build a fully-terminated training example (all three turns closed)."""
    return turn("system", system) + turn("user", user) + turn("assistant", assistant)


def multi_turn_prompt(messages: Iterable[tuple[str, str]]) -> str:
    """Build an inference prompt from (role, content) pairs, ending open-assistant."""
    rendered = "".join(turn(role, content) for role, content in messages)
    return rendered + f"{IM_START}assistant\n"
