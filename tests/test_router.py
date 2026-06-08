"""Tests for HAI-Router classification."""

from __future__ import annotations

import pytest

from engine.router import HAIRouter, TaskType


@pytest.fixture
def router() -> HAIRouter:
    return HAIRouter()


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("fix the null pointer exception in parse_config", TaskType.FIX),
        ("this function crashes on empty input", TaskType.FIX),
        ("add a rate limiter to the API", TaskType.BUILD),
        ("implement user authentication", TaskType.BUILD),
        ("refactor this class to use dependency injection", TaskType.REFACTOR),
        ("extract the validation logic", TaskType.REFACTOR),
        ("review this PR for security vulnerabilities", TaskType.REVIEW),
        ("audit the authentication flow", TaskType.REVIEW),
        ("add docstrings to all public methods", TaskType.DOCWRITE),
        ("write a README section", TaskType.DOCWRITE),
        ("explain how the caching mechanism works", TaskType.EXPLAIN),
        ("what does calculate_tax do?", TaskType.EXPLAIN),
    ],
)
def test_rule_based_classification(router: HAIRouter, message: str, expected: TaskType) -> None:
    result = router.classify(message)
    assert result.task_type == expected
    assert result.confidence > 0.5
    assert result.method == "rules"


def test_empty_message(router: HAIRouter) -> None:
    result = router.classify("")
    assert result.task_type == TaskType.FIX
    assert result.confidence == 0.5


def test_confidence_range(router: HAIRouter) -> None:
    result = router.classify("fix bug error crash debug patch")
    assert 0.0 < result.confidence <= 1.0
