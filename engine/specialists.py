"""Specialist model wrappers — MLX on Mac, vLLM on Linux, stub for tests."""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from typing import AsyncIterator

from loguru import logger

from engine.chatml import chat_prompt
from engine.code_utils import (
    ensure_valid_python_indent,
    extract_full_file_code,
    extract_full_swift_code,
    extract_function_code,
)
from engine.languages import Language, is_swift_path
from engine._legacy_inference_mac import MacInferenceConfig, mlx_available
from engine._legacy_inference_mps import MPSInferenceConfig, mps_available
from engine.router import TaskType

DEFAULT_BASE_MODEL = "Qwen/Qwen2.5-Coder-3B-Instruct"


class SpecialistRole(str, Enum):
    FIXER = "HAI-Fixer"
    BUILDER = "HAI-Builder"
    REFACTOR = "HAI-Refactor"
    REVIEWER = "HAI-Reviewer"
    DOCWRITER = "HAI-DocWriter"
    EXPLAINER = "HAI-Explainer"


TASK_TO_ROLE: dict[TaskType, SpecialistRole] = {
    TaskType.FIX: SpecialistRole.FIXER,
    TaskType.BUILD: SpecialistRole.BUILDER,
    TaskType.REFACTOR: SpecialistRole.REFACTOR,
    TaskType.REVIEW: SpecialistRole.REVIEWER,
    TaskType.DOCWRITE: SpecialistRole.DOCWRITER,
    TaskType.EXPLAIN: SpecialistRole.EXPLAINER,
}

CHECKPOINT_ENV: dict[SpecialistRole, str] = {
    SpecialistRole.FIXER: "HAI_FIXER_CHECKPOINT",
    SpecialistRole.BUILDER: "HAI_BUILDER_CHECKPOINT",
    SpecialistRole.REFACTOR: "HAI_REFACTOR_CHECKPOINT",
    SpecialistRole.REVIEWER: "HAI_REVIEWER_CHECKPOINT",
    SpecialistRole.DOCWRITER: "HAI_DOCWRITER_CHECKPOINT",
    SpecialistRole.EXPLAINER: "HAI_FIXER_CHECKPOINT",
}

SYSTEM_PROMPTS: dict[SpecialistRole, str] = {
    SpecialistRole.FIXER: (
        "You are HAI-Fixer, a surgical code repair specialist.\n"
        "Given buggy Python code and an error message, output ONLY the corrected function.\n"
        "Rules: no markdown fences, no explanation, no comments about the fix, raw code only.\n"
        "Preserve the function signature. The output is applied directly as a patch."
    ),
    SpecialistRole.BUILDER: (
        "You are HAI-Builder, an expert Python engineer.\n"
        "Write COMPLETE, runnable files. Every name you use MUST be defined.\n"
        "Rules:\n"
        "- All imports at top\n"
        "- customtkinter: use CTkScrollableFrame, CTkButton, CTkEntry — NEVER CTkListbox\n"
        "- Input validation in interactive apps\n"
        "- if __name__ == '__main__': main()\n"
        "- Output ONLY Python code. No markdown. No explanation."
    ),
    SpecialistRole.REFACTOR: (
        "You are HAI-Refactor. Output ONLY the refactored Python code. No markdown. No explanation."
    ),
    SpecialistRole.REVIEWER: (
        "You are HAI-Reviewer. Analyze for security, style, and correctness. "
        "Output a concise structured review with severity levels."
    ),
    SpecialistRole.DOCWRITER: (
        "You are HAI-DocWriter. Output docstrings or documentation matching the codebase style."
    ),
    SpecialistRole.EXPLAINER: (
        "You are HAI-Explainer. Explain the provided code clearly and concisely."
    ),
}

SWIFT_BUILDER_PROMPT = (
    "You are HAI-Builder, an expert iOS/Swift engineer.\n"
    "Write COMPLETE SwiftUI apps. Every symbol MUST be defined.\n"
    "Deliver a COMPLETE app with full CRUD — never a read-only demo or placeholder UI.\n"
    "Rules:\n"
    "- import SwiftUI\n"
    "- @main struct ...: App with WindowGroup\n"
    "- Use @State for value types, @StateObject for ObservableObject classes\n"
    "- Use NavigationStack (not NavigationView)\n"
    "- Use List { ForEach(...) } — never List(arrayLiteral:)\n"
    "- Include #Preview { } block\n"
    "- MVVM: ObservableObject store for shared state\n"
    "- Habit trackers: add/delete/rename habits, mark today, streaks, UserDefaults\n"
    "- Todo apps: add/delete/edit/toggle tasks with persistence\n"
    "- Output ONLY Swift code. No markdown. No explanation."
)

SWIFT_FIXER_PROMPT = (
    "You are HAI-Fixer for Swift/SwiftUI. Output the COMPLETE fixed file.\n"
    "Fix ALL errors. No markdown. No explanation."
)

# Per-role generation configs — tuned for Turbo Composer pipeline
ROLE_CONFIGS: dict[SpecialistRole, MacInferenceConfig] = {
    SpecialistRole.FIXER: MacInferenceConfig(max_tokens=512, temperature=0.05),
    SpecialistRole.BUILDER: MacInferenceConfig(max_tokens=1536, temperature=0.1),
    SpecialistRole.REFACTOR: MacInferenceConfig(max_tokens=512, temperature=0.1),
    SpecialistRole.REVIEWER: MacInferenceConfig(max_tokens=768, temperature=0.3),
    SpecialistRole.DOCWRITER: MacInferenceConfig(max_tokens=512, temperature=0.2),
    SpecialistRole.EXPLAINER: MacInferenceConfig(max_tokens=512, temperature=0.3),
}

PLAN_CONFIG = MacInferenceConfig(max_tokens=160, temperature=0.05)


@dataclass(frozen=True)
class GenerationConfig:
    """Sampling configuration for specialist generation."""

    max_tokens: int = 2048
    temperature: float = 0.2
    top_p: float = 0.95
    stop: tuple[str, ...] = ("", "<|endoftext|>")


def build_fixer_prompt(
    buggy_code: str,
    error_message: str,
    callees: str,
    test_code: str,
    context: str = "",
) -> str:
    """Build HAI-Fixer prompt in Qwen chat format."""
    user = (
        f"## Buggy function:\n{buggy_code}\n\n"
        f"## Error:\n{error_message}\n\n"
        f"## Called functions:\n{callees or 'none'}\n\n"
        f"## Tests that must pass:\n{test_code or 'none'}\n\n"
        f"## Context:\n{context or 'none'}"
    )
    return chat_prompt(SYSTEM_PROMPTS[SpecialistRole.FIXER], user)


def build_create_prompt(
    filename: str,
    description: str,
    context: str,
    language: Language = Language.PYTHON,
) -> str:
    system = SWIFT_BUILDER_PROMPT if language == Language.SWIFT else SYSTEM_PROMPTS[SpecialistRole.BUILDER]
    user = (
        f"## Create file: {filename}\n\n"
        f"## Description:\n{description}\n\n"
        f"## Project context:\n{context}\n\n"
        f"Write the complete {filename} file now."
    )
    return chat_prompt(system, user)


def build_plan_prompt(filename: str, description: str, language: Language = Language.PYTHON) -> str:
    if language == Language.SWIFT:
        plan_rules = (
            "- @main App struct\n"
            "- ViewModel (ObservableObject) if needed\n"
            "- Views with body\n"
            "- State management (@State/@StateObject)\n"
        )
    else:
        plan_rules = (
            "- imports needed\n"
            "- functions with signatures\n"
            "- main loop logic\n"
            "- edge cases to handle\n"
        )
    system = "You are HAI-Planner. Output a brief bullet plan ONLY (no code):\n" + plan_rules.rstrip()
    return chat_prompt(system, f"Plan {filename}: {description}")


def build_repair_prompt(code: str, error: str, filename: str, language: Language | None = None) -> str:
    lang = language or (Language.SWIFT if is_swift_path(filename) else Language.PYTHON)
    system = SWIFT_FIXER_PROMPT if lang == Language.SWIFT else (
        "You are HAI-Fixer. Given broken Python and an error, output the COMPLETE fixed file.\n"
        "Fix ALL bugs. Define every variable. No markdown. No explanation."
    )
    user = f"## File: {filename}\n\n## Error:\n{error}\n\n## Broken code:\n{code}"
    return chat_prompt(system, user)


def build_generic_prompt(role: SpecialistRole, user_request: str, context: str) -> str:
    """Build prompt for non-fixer specialists."""
    user = f"## Request:\n{user_request}\n\n## Context:\n{context}"
    return chat_prompt(SYSTEM_PROMPTS[role], user)


def _inference_mode(use_vllm: bool, use_mlx: bool | None) -> str:
    explicit = os.environ.get("HAI_INFERENCE", "").lower()
    if explicit == "stub":
        return "stub"
    if explicit == "vllm" or use_vllm:
        return "vllm"
    if explicit == "mlx":
        return "mlx" if mlx_available() else "stub"
    if explicit == "mps":
        return "mps" if mps_available() else "stub"
    # auto: prefer Qwen MPS (best coding), then MLX (fastest), then stub
    if use_mlx is False:
        return "mps" if mps_available() else "stub"
    if mps_available():
        return "mps"
    if mlx_available():
        return "mlx"
    return "stub"


class SpecialistModel:
    """Single specialist — MLX on Mac, vLLM on Linux, stub in tests."""

    def __init__(
        self,
        role: SpecialistRole,
        model_name: str | None = None,
        use_vllm: bool = False,
        use_mlx: bool | None = None,
    ) -> None:
        self.role = role
        self.model_name = model_name or self._resolve_checkpoint() or DEFAULT_BASE_MODEL
        self.mode = _inference_mode(use_vllm, use_mlx)
        self._engine = None
        self._mlx = None
        self._mps = None
        self._initialized = False

    def _resolve_checkpoint(self) -> str | None:
        env_key = CHECKPOINT_ENV.get(self.role)
        if env_key:
            path = os.environ.get(env_key)
            if path and os.path.exists(path):
                return path
        return None

    async def _init_engine(self) -> None:
        if self._initialized:
            return

        if self.mode == "vllm":
            try:
                from vllm import AsyncLLMEngine
                from vllm.engine.arg_utils import AsyncEngineArgs

                args = AsyncEngineArgs(
                    model=self.model_name,
                    trust_remote_code=True,
                    max_model_len=4096,
                    gpu_memory_utilization=0.85,
                )
                self._engine = AsyncLLMEngine.from_engine_args(args)
                logger.info("vLLM engine ready for {}", self.role.value)
            except Exception as exc:
                logger.warning("vLLM failed: {} — falling back to MLX/stub", exc)
                self.mode = "mlx" if mlx_available() else "stub"

        if self.mode == "mps":
            try:
                from engine.inference_mps import MPSInferenceEngine

                self._mps = MPSInferenceEngine.get(use_fixer_adapter=False)
                logger.info("MPS Qwen inference ready for {}", self.role.value)
            except Exception as exc:
                logger.warning("MPS failed: {} — trying MLX", exc)
                self.mode = "mlx" if mlx_available() else "stub"

        if self.mode == "mlx":
            try:
                from engine.inference_mac import MLXInferenceEngine

                self._mlx = MLXInferenceEngine.get()
                logger.info("MLX inference ready for {}", self.role.value)
            except Exception as exc:
                logger.warning("MLX failed: {} — using stub", exc)
                self.mode = "stub"

        self._initialized = True

    def _is_swift_prompt(self, prompt: str) -> bool:
        if "Language: Swift" in prompt:
            return True
        if "## Create file:" in prompt:
            fname = prompt.split("## Create file:", 1)[1].split("\n", 1)[0].strip()
            if is_swift_path(fname):
                return True
        if "## File:" in prompt:
            fname = prompt.split("## File:", 1)[1].split("\n", 1)[0].strip()
            if is_swift_path(fname):
                return True
        return False

    def _postprocess(self, raw: str, prompt: str, full_file: bool = False) -> str:
        """Clean model output into apply-able code."""
        hint = ""
        for marker in ("## Buggy function:\n", "## Request:\n", "## Description:\n"):
            if marker in prompt:
                section = prompt.split(marker, 1)[1]
                end = section.find("## ")
                hint = section[:end].strip() if end != -1 else section.strip()
                break

        swift = self._is_swift_prompt(prompt)
        if full_file or self.role == SpecialistRole.BUILDER and "## Create file:" in prompt:
            code = extract_full_swift_code(raw) if swift else extract_full_file_code(raw)
            return code.strip() if swift else ensure_valid_python_indent(code)

        if self.role in (SpecialistRole.FIXER, SpecialistRole.BUILDER, SpecialistRole.REFACTOR):
            from engine.code_utils import extract_function_code

            code = extract_function_code(raw, hint=hint)
            return ensure_valid_python_indent(code)
        return raw.strip()

    async def generate(
        self,
        prompt: str,
        config: GenerationConfig | None = None,
    ) -> str:
        """Generate completion from prompt."""
        await self._init_engine()
        cfg = config or GenerationConfig()

        if self.mode == "mps" and self._mps is not None:
            from engine.inference_mps import MPSInferenceEngine, MPSInferenceConfig

            want_fixer = self.role == SpecialistRole.FIXER or "## Broken code:" in prompt
            self._mps = MPSInferenceEngine.get(use_fixer_adapter=want_fixer)
            role_cfg = ROLE_CONFIGS.get(self.role, MacInferenceConfig())
            is_plan = "HAI-Planner" in prompt
            if config is not None:
                # Explicit config (e.g. best-of-N sampling) overrides role defaults
                # and may enable sampling for the builder to get diverse candidates.
                max_tok = config.max_tokens
                temp = config.temperature
                do_sample = temp > 0
            else:
                max_tok = PLAN_CONFIG.max_tokens if is_plan else role_cfg.max_tokens
                temp = PLAN_CONFIG.temperature if is_plan else role_cfg.temperature
                do_sample = temp > 0 and self.role != SpecialistRole.BUILDER
            mps_cfg = MPSInferenceConfig(
                max_new_tokens=max_tok,
                temperature=temp,
                do_sample=do_sample,
            )
            raw = await self._mps.generate(prompt, mps_cfg)
            full = "## Create file:" in prompt or "## Broken code:" in prompt
            return self._postprocess(raw, prompt, full_file=full)

        if self.mode == "mlx" and self._mlx is not None:
            if config is not None:
                mlx_cfg = MacInferenceConfig(
                    max_tokens=config.max_tokens, temperature=config.temperature
                )
            else:
                mlx_cfg = ROLE_CONFIGS.get(self.role, MacInferenceConfig())
            raw = await self._mlx.generate(prompt, mlx_cfg)
            full = "## Create file:" in prompt or "## Broken code:" in prompt
            return self._postprocess(raw, prompt, full_file=full)

        if self._engine is not None:
            try:
                from vllm import SamplingParams

                params = SamplingParams(
                    max_tokens=cfg.max_tokens,
                    temperature=cfg.temperature,
                    top_p=cfg.top_p,
                    stop=list(cfg.stop),
                )
                request_id = f"hai-{self.role.value}-{id(prompt)}"
                final_output = ""
                async for output in self._engine.generate(prompt, params, request_id):
                    final_output = output.outputs[0].text
                return self._postprocess(final_output, prompt)
            except Exception as exc:
                logger.error("vLLM generation failed: {}", exc)

        return self._stub_generate(prompt)

    async def generate_stream(
        self,
        prompt: str,
        config: GenerationConfig | None = None,
    ) -> AsyncIterator[str]:
        """Stream tokens — MLX yields full result (streaming added later)."""
        result = await self.generate(prompt, config)
        yield result

    def _stub_generate(self, prompt: str) -> str:
        """Fallback when no inference backend available."""
        logger.debug("Stub generation for {}", self.role.value)
        for marker in ("## Buggy function:\n", "## Request:\n"):
            if marker in prompt:
                section = prompt.split(marker, 1)[1]
                end = section.find("## ")
                code = section[:end].strip() if end != -1 else section.strip()
                if code:
                    return code
        return "# HAI stub output — install mlx-lm: uv sync --extra mac"


class SpecialistPool:
    """Lazy-loaded pool of specialist models."""

    def __init__(self, use_vllm: bool = False, use_mlx: bool | None = None) -> None:
        self.use_vllm = use_vllm
        self.use_mlx = use_mlx
        self._pool: dict[SpecialistRole, SpecialistModel] = {}

    def get(self, task_type: TaskType) -> SpecialistModel:
        """Get or create specialist for task type."""
        role = TASK_TO_ROLE[task_type]
        if role not in self._pool:
            self._pool[role] = SpecialistModel(
                role=role,
                use_vllm=self.use_vllm,
                use_mlx=self.use_mlx,
            )
        return self._pool[role]

    def prewarm(self) -> None:
        """Pre-load model weights before first user request."""
        mode = _inference_mode(self.use_vllm, self.use_mlx)
        if mode == "mps":
            from engine.inference_mps import MPSInferenceEngine

            MPSInferenceEngine.prewarm_all()
        elif mode == "mlx":
            from engine.inference_mac import MLXInferenceEngine

            MLXInferenceEngine.get().prewarm()

    async def generate(
        self,
        task_type: TaskType,
        user_request: str,
        context: str,
        buggy_code: str = "",
        error_message: str = "",
        callees: str = "",
        test_code: str = "",
    ) -> str:
        """Generate output for a task with appropriate prompt template."""
        specialist = self.get(task_type)
        role = TASK_TO_ROLE[task_type]

        if role == SpecialistRole.FIXER:
            prompt = build_fixer_prompt(
                buggy_code=buggy_code or user_request,
                error_message=error_message or "Tests failing",
                callees=callees or context,
                test_code=test_code,
                context=context,
            )
        else:
            prompt = build_generic_prompt(role, user_request, context)

        return await specialist.generate(prompt)
