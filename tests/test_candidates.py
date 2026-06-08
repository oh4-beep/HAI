"""Tests for execution-grounded candidate scoring and selection."""

from engine.candidates import (
    score_python_candidate,
    score_candidate,
    select_best,
)
from engine.languages import Language

GOOD = '''\
def add(a, b):
    return a + b


def main():
    print(add(2, 3))


if __name__ == "__main__":
    main()
'''

BROKEN_SYNTAX = "def add(a, b)\n    return a + b\n"

PLACEHOLDER = '''\
def add(a, b):
    raise NotImplementedError  # TODO: implement
'''

UNDEFINED_CALL = '''\
def main():
    result = compute_everything()
    return result
'''


def test_good_candidate_scores_high_and_usable():
    s = score_python_candidate(GOOD)
    assert s.syntax_ok
    assert s.placeholders == 0
    assert s.usable
    assert s.score > 5


def test_broken_syntax_is_heavily_penalized():
    s = score_python_candidate(BROKEN_SYNTAX)
    assert not s.syntax_ok
    assert not s.usable
    assert s.score < 0


def test_placeholders_detected_and_penalized():
    s = score_python_candidate(PLACEHOLDER)
    assert s.placeholders >= 1
    assert not s.usable  # has holes
    good = score_python_candidate(GOOD)
    assert good.score > s.score


def test_undefined_call_penalized_below_clean():
    bad = score_python_candidate(UNDEFINED_CALL)
    good = score_python_candidate(GOOD)
    assert good.score > bad.score


def test_stub_and_empty_score_floor():
    assert score_python_candidate("").score <= -100
    assert score_python_candidate("# HAI stub output").score <= -100


def test_select_best_picks_the_working_one():
    cands = [BROKEN_SYNTAX, PLACEHOLDER, GOOD]
    idx, score = select_best(cands, Language.PYTHON)
    assert idx == 2
    assert score.usable


def test_select_best_empty_raises():
    import pytest

    with pytest.raises(ValueError):
        select_best([])


def test_swift_scoring_ranks_by_completeness():
    short = "import SwiftUI"
    longer = "import SwiftUI\n" + "struct V: View { var body: some View { Text(\"hi\") } }\n" * 10
    assert score_candidate(longer, Language.SWIFT).score > score_candidate(short, Language.SWIFT).score


def test_smoke_run_rewards_running_code():
    runnable = score_python_candidate(GOOD, smoke_run=True)
    assert runnable.runs
    assert runnable.score > score_python_candidate(GOOD, smoke_run=False).score
