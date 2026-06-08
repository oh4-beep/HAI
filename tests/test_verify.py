"""Tests for verify loop and test executor."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from data.executor import detect_test_framework, run_tests
from engine.verify import VerifyLoop, apply_patch_to_source, verify_output


@pytest.fixture
def sample_repo() -> Path:
    with tempfile.TemporaryDirectory(prefix="hai_verify_") as tmp:
        repo = Path(tmp)
        (repo / "main.py").write_text(
            "def calculate_tax(amount):\n"
            "    if amount is None:\n"
            "        return 0\n"
            "    return amount * 0.1\n",
            encoding="utf-8",
        )
        (repo / "test_main.py").write_text(
            "from main import calculate_tax\n\n"
            "def test_calculate_tax():\n"
            "    assert calculate_tax(100) == 10\n"
            "    assert calculate_tax(None) == 0\n",
            encoding="utf-8",
        )
        yield repo


def test_detect_pytest(sample_repo: Path) -> None:
    fw = detect_test_framework(sample_repo)
    assert fw.value == "pytest"


def test_run_tests_pass(sample_repo: Path) -> None:
    result = run_tests(sample_repo, timeout=30)
    assert result.passed is True


def test_run_tests_fail(sample_repo: Path) -> None:
    main = sample_repo / "main.py"
    original = main.read_text(encoding="utf-8")
    main.write_text(
        "def calculate_tax(amount):\n    return amount * 0.2\n",
        encoding="utf-8",
    )
    try:
        result = run_tests(sample_repo, timeout=30)
        assert result.passed is False
    finally:
        main.write_text(original, encoding="utf-8")


def test_apply_patch_raw_code() -> None:
    original = "def foo():\n    return 1\n"
    patched = "def foo():\n    return 2\n"
    result = apply_patch_to_source(original, patched)
    assert result == patched


@pytest.mark.asyncio
async def test_verify_output_pass(sample_repo: Path) -> None:
    good_code = (
        "def calculate_tax(amount):\n"
        "    if amount is None:\n"
        "        return 0\n"
        "    return amount * 0.1\n"
    )
    result = await verify_output(
        generated_code=good_code,
        repo_path=sample_repo,
        file_path="main.py",
        original_code=good_code,
    )
    assert result.passed is True
    assert result.attempts >= 1


@pytest.mark.asyncio
async def test_verify_loop_wrapper(sample_repo: Path) -> None:
    loop = VerifyLoop(sample_repo)
    good_code = (
        "def calculate_tax(amount):\n"
        "    if amount is None:\n"
        "        return 0\n"
        "    return amount * 0.1\n"
    )
    result = await loop.run(good_code, "main.py")
    assert result.passed is True
