"""Tests for canonical Qwen ChatML formatting (engine.chatml)."""

from engine.chatml import chat_example, chat_prompt, multi_turn_prompt, turn
from engine.specialists import (
    SpecialistRole,
    build_create_prompt,
    build_fixer_prompt,
    build_generic_prompt,
    build_plan_prompt,
    build_repair_prompt,
)


def test_turn_is_terminated():
    assert turn("user", "hi") == "<|im_start|>user\nhi<|im_end|>\n"


def test_chat_prompt_opens_assistant_turn():
    p = chat_prompt("sys", "usr")
    assert p == (
        "<|im_start|>system\nsys<|im_end|>\n"
        "<|im_start|>user\nusr<|im_end|>\n"
        "<|im_start|>assistant\n"
    )
    # assistant turn must be left open for the model to complete
    assert p.endswith("<|im_start|>assistant\n")
    assert p.count("<|im_end|>") == 2


def test_chat_example_closes_all_turns():
    ex = chat_example("sys", "usr", "out")
    assert ex.endswith("<|im_start|>assistant\nout<|im_end|>\n")
    assert ex.count("<|im_end|>") == 3


def test_multi_turn_prompt_ends_open():
    p = multi_turn_prompt([("system", "s"), ("user", "u")])
    assert p.endswith("<|im_start|>assistant\n")
    assert p.count("<|im_end|>") == 2


def test_all_specialist_builders_emit_terminators():
    builders = [
        build_fixer_prompt("def f(): pass", "boom", "", ""),
        build_create_prompt("app.py", "a todo app", "ctx"),
        build_generic_prompt(SpecialistRole.REVIEWER, "review this", "ctx"),
        build_plan_prompt("app.py", "a todo app"),
        build_repair_prompt("def f(): pass", "boom", "app.py"),
    ]
    for prompt in builders:
        # system + user closed, assistant left open
        assert prompt.count("<|im_end|>") == 2, prompt
        assert prompt.endswith("<|im_start|>assistant\n"), prompt
        # no run-on turn: an im_start for system/user/assistant each
        assert prompt.count("<|im_start|>") == 3, prompt
