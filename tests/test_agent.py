"""Tests for conversational agent."""

from __future__ import annotations

import os

import pytest

from engine.intent import Intent, infer_filename, parse_intent
from engine.workspace import sanitize_path


def test_sanitize_path_trailing_comma() -> None:
    assert sanitize_path(".,").resolve() == sanitize_path(".").resolve()
    assert sanitize_path("foo,").name == "foo"


def test_infer_filename_rps() -> None:
    assert infer_filename("rock paper scissors game against the computer") == "rps.py"


def test_infer_filename_tictactoe() -> None:
    assert infer_filename("tic tac toe vs computer random") == "tictactoe.py"


def test_infer_filename_swift_todo() -> None:
    path = infer_filename("ios todo app swiftui")
    assert "TodoApp" in path and path.endswith(".swift")


def test_parse_intent_create_implicit() -> None:
    intent, payload = parse_intent("rock paper scissors game in python")
    assert intent == Intent.CREATE
    assert "rock paper" in payload


def test_parse_intent_run() -> None:
    intent, _ = parse_intent("run it")
    assert intent == Intent.RUN
