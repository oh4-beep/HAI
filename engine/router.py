"""HAI-Router: fast task classifier (<30ms target on CPU).

Loads a fine-tuned DistilBERT checkpoint when available; falls back to
rule-based keyword matching.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from loguru import logger

# TODO: Load trained HAI-Router checkpoint from HAI_ROUTER_CHECKPOINT env var
# when available. Currently uses rule-based fallback.


WEB = ["html", "css", "javascript", "web app", "webpage",
       "single file", "index.html", "frontend", "browser",
       "todo list web", "website"]

class TaskType(str, Enum):
    FIX = "fix"
    BUILD = "build"
    REFACTOR = "refactor"
    REVIEW = "review"
    DOCWRITE = "docwrite"
    EXPLAIN = "explain"
    WEB = "web"


@dataclass(frozen=True)
class RouteResult:
    """Classification result from the router."""

    task_type: TaskType
    confidence: float
    method: str  # "model" or "rules"


# Rule-based keyword patterns (ordered by specificity — docwrite before build
# because "add docstrings" and "write README" match both).
_RULE_PATTERNS: list[tuple[TaskType, list[str], float]] = [
    (
        TaskType.WEB,
        [
            r"\bhtml\b",
            r"\bcss\b",
            r"\bjavascript\b",
            r"\bweb app\b",
            r"\bwebpage\b",
            r"\bsingle file\b",
            r"\bindex\.html\b",
            r"\bfrontend\b",
            r"\bbrowser\b",
        ],
        0.90,
    ),
    (
        TaskType.DOCWRITE,
        [
            r"\bdocstring",
            r"\bcomment",
            r"\breadme\b",
            r"\bdocument\b",
            r"\bdoc\b",
            r"\bexplain\s+in\s+comments\b",
        ],
        0.84,
    ),
    (
        TaskType.FIX,
        [
            r"\bfix\b",
            r"\bbug\b",
            r"\berror\b",
            r"\bcrash",
            r"\bfail",
            r"\bbroken\b",
            r"\bdebug\b",
            r"\bpatch\b",
            r"\brepair\b",
            r"\bresolve\b",
        ],
        0.85,
    ),
    (
        TaskType.BUILD,
        [
            r"\bbuild\b",
            r"\bcreate\b",
            r"\badd\b",
            r"\bimplement\b",
            r"\bwrite\b",
            r"\bgenerate\b",
            r"\bnew\b",
            r"\bscaffold\b",
        ],
        0.80,
    ),
    (
        TaskType.REFACTOR,
        [
            r"\brefactor\b",
            r"\brestructure\b",
            r"\breorganize\b",
            r"\bclean\s*up\b",
            r"\bsimplify\b",
            r"\brename\b",
            r"\bextract\b",
            r"\bmove\b",
        ],
        0.82,
    ),
    (
        TaskType.REVIEW,
        [
            r"\breview\b",
            r"\baudit\b",
            r"\bsecurity\b",
            r"\bvulnerab",
            r"\bcheck\b",
            r"\bcritique\b",
            r"\binspect\b",
            r"\blint\b",
        ],
        0.83,
    ),
    (
        TaskType.EXPLAIN,
        [
            r"\bexplain\b",
            r"\bwhat\s+does\b",
            r"\bhow\s+does\b",
            r"\bunderstand\b",
            r"\bdescribe\b",
            r"\bclarify\b",
        ],
        0.78,
    ),
]


class HAIRouter:
    """Task router for HAI-1.0 specialist dispatch."""

    def __init__(self, checkpoint_path: str | Path | None = None) -> None:
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path else None
        self._model = None
        self._tokenizer = None
        self._load_model()

    def _load_model(self) -> None:
        """Attempt to load trained classifier checkpoint."""
        env_path = os.environ.get("HAI_ROUTER_CHECKPOINT")
        path = self.checkpoint_path or (Path(env_path) if env_path else None)

        if path is None or not path.exists():
            logger.debug("No router checkpoint found — using rule-based fallback")
            return

        try:
            from transformers import AutoModelForSequenceClassification, AutoTokenizer

            self._tokenizer = AutoTokenizer.from_pretrained(str(path))
            self._model = AutoModelForSequenceClassification.from_pretrained(str(path))
            self._model.eval()
            logger.info("Loaded HAI-Router from {}", path)
        except ImportError:
            logger.warning("transformers not available for router model")
        except OSError as exc:
            logger.warning("Failed to load router checkpoint {}: {}", path, exc)

    def _classify_with_model(self, text: str) -> RouteResult | None:
        """Classify using fine-tuned DistilBERT."""
        if self._model is None or self._tokenizer is None:
            return None

        try:
            import torch

            inputs = self._tokenizer(
                text,
                return_tensors="pt",
                truncation=True,
                max_length=256,
                padding=True,
            )
            with torch.no_grad():
                outputs = self._model(**inputs)
                probs = outputs.logits.softmax(dim=-1)[0]
                idx = int(probs.argmax())
                confidence = float(probs[idx])

            id2label = self._model.config.id2label
            label = id2label.get(str(idx), id2label.get(idx, "fix"))
            task_type = TaskType(label)
            return RouteResult(task_type=task_type, confidence=confidence, method="model")
        except Exception as exc:
            logger.warning("Model classification failed: {}", exc)
            return None

    def _classify_with_rules(self, text: str) -> RouteResult:
        """Rule-based keyword classification fallback."""
        text_lower = text.lower()
        best_type = TaskType.FIX
        best_confidence = 0.5
        best_matches = 0

        for task_type, patterns, base_conf in _RULE_PATTERNS:
            matches = sum(1 for p in patterns if re.search(p, text_lower))
            if matches > best_matches:
                best_matches = matches
                best_type = task_type
                best_confidence = min(base_conf + matches * 0.03, 0.95)

        return RouteResult(
            task_type=best_type,
            confidence=best_confidence,
            method="rules",
        )

    def classify(self, text: str) -> RouteResult:
        """Classify user message into a task type."""
        text = text.strip()
        if not text:
            return RouteResult(task_type=TaskType.FIX, confidence=0.5, method="rules")

        # Always check WEB rules first, because the model doesn't know about WEB
        rule_result = self._classify_with_rules(text)
        if rule_result.task_type == TaskType.WEB and rule_result.confidence >= 0.8:
            return rule_result

        result = self._classify_with_model(text)
        if result is not None:
            return result

        return rule_result
