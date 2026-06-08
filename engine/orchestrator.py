"""Main HAI-1.0 pipeline: route → extract → generate → verify."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from engine.ast_context import ASTContextEngine, format_context
from engine.repo_graph import ExtractedContext
from engine.router import HAIRouter, RouteResult, TaskType
from engine.specialists import SpecialistPool
from engine.verify import VerifyLoop, VerifyResult


@dataclass(frozen=True)
class HAIResult:
    """Final result from the HAI orchestrator."""

    code: str
    verified: bool
    attempts: int
    task_type: TaskType
    route_confidence: float
    context: ExtractedContext | None
    error_log: str = ""
    needs_human_review: bool = False


class HAIOrchestrator:
    """Orchestrates the full HAI-1.0 coding pipeline."""

    def __init__(
        self,
        repo_path: str | Path,
        use_vllm: bool = False,
        use_mlx: bool | None = None,
        prewarm: bool = False,
    ) -> None:
        self.repo_path = Path(repo_path).resolve()
        self.router = HAIRouter()
        self.context_engine = ASTContextEngine(self.repo_path)
        self.specialists = SpecialistPool(use_vllm=use_vllm, use_mlx=use_mlx)
        if prewarm:
            self.specialists.prewarm()
        self._verify_loop: VerifyLoop | None = None

    def _make_retry_fn(self, task_type: TaskType, context: str, user_request: str):
        async def retry_fn(original_code: str, failed_patch: str, error_log: str) -> str:
            logger.info("Retrying generation after verify failure")
            return await self.specialists.generate(
                task_type=task_type,
                user_request=user_request,
                context=f"{context}\n\nPrevious errors:\n{error_log}",
                buggy_code=failed_patch or original_code,
                error_message=error_log,
            )

        return retry_fn

    async def run(
        self,
        user_request: str,
        task_type: TaskType | None = None,
    ) -> HAIResult:
        """Execute the full pipeline."""
        route: RouteResult = self.router.classify(user_request)
        if task_type is not None:
            route = RouteResult(task_type=task_type, confidence=1.0, method="forced")
        logger.info(
            "Routed to {} (confidence={:.2f}, method={})",
            route.task_type.value,
            route.confidence,
            route.method,
        )

        ctx = self.context_engine.extract_for_request(user_request, route.task_type.value)
        context_str = format_context(ctx) if ctx else "No symbol context available."

        buggy_code = ctx.function_node if ctx else ""
        test_code = "\n\n".join(ctx.tests) if ctx else ""

        raw_output = await self.specialists.generate(
            task_type=route.task_type,
            user_request=user_request,
            context=context_str,
            buggy_code=buggy_code,
            callees="\n\n".join(ctx.callees) if ctx else "",
            test_code=test_code,
        )

        file_path = ctx.file_path if ctx else "main.py"
        original_code = ctx.function_node if ctx else ""

        retry_fn = self._make_retry_fn(route.task_type, context_str, user_request)
        verify_loop = VerifyLoop(self.repo_path, retry_fn=retry_fn)
        verify_result: VerifyResult = await verify_loop.run(
            generated_code=raw_output,
            file_path=file_path,
            original_code=original_code,
        )

        return HAIResult(
            code=verify_result.final_code,
            verified=verify_result.passed,
            attempts=verify_result.attempts,
            task_type=route.task_type,
            route_confidence=route.confidence,
            context=ctx,
            error_log=verify_result.error_log,
            needs_human_review=verify_result.needs_human_review,
        )


async def run(user_request: str, repo_path: str) -> HAIResult:
    """Convenience function for the main pipeline."""
    orchestrator = HAIOrchestrator(repo_path)
    return await orchestrator.run(user_request)


def _demo() -> None:
    """Demo entry point for scaffold testing."""
    import sys
    import tempfile

    # Create a minimal test repo
    with tempfile.TemporaryDirectory(prefix="hai_demo_") as tmp:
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

        request = 'fix the bug in calculate_tax()'
        result = asyncio.run(run(request, str(repo)))

        logger.info("Task: {}", result.task_type.value)
        logger.info("Verified: {}", result.verified)
        logger.info("Attempts: {}", result.attempts)
        logger.info("Code:\n{}", result.code)

        if not result.verified:
            sys.exit(1)


if __name__ == "__main__":
    _demo()
