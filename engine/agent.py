"""Conversational HAI agent — one sentence in, verified code out."""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Any, List

from loguru import logger

from engine.intent import Intent, infer_filename, is_blank_message, parse_intent
from engine.languages import is_swift_path
from engine.session import load_session, save_session
from engine.tools import list_dir, run_python
from engine.workspace import ProjectWorkspace, sanitize_path

# Import the new HAI-2.0 pipeline components
from synth.model import SpecSynthesizer
from planner.model import CompositionPlanner
from stitcher.compose import compose
from stitcher.schema import Recipe, RecipeStep
from refiner.mcts import MCTSRefiner
from refiner.evaluator import ExecutionEvaluator

@dataclass(frozen=True)
class AgentResult:
    success: bool
    message: str
    file_path: Path | None = None
    code: str = ""
    action: str = ""

_workspace: ProjectWorkspace | None = None
_last_file: Path | None = None

# Global pipeline components
_synth: SpecSynthesizer | None = None
_planner: CompositionPlanner | None = None
_refiner: MCTSRefiner | None = None

def get_workspace() -> ProjectWorkspace:
    global _workspace
    if _workspace is not None:
        return _workspace
    return ProjectWorkspace.current()

def set_workspace(ws: ProjectWorkspace) -> None:
    global _workspace
    _workspace = ws

def init_pipeline():
    """Initialize the HAI-2.0 pipeline components."""
    global _synth, _planner, _refiner
    
    if _synth is None:
        logger.info("Initializing Spec Synthesizer...")
        try:
            _synth = SpecSynthesizer()
            _synth.load()
        except ImportError:
            logger.warning("SpecSynthesizer failed to load (MLX not installed?)")
            _synth = None
        
    if _planner is None:
        logger.info("Initializing Composition Planner...")
        try:
            _planner = CompositionPlanner()
            _planner.load()
        except ImportError:
            logger.warning("CompositionPlanner failed to load (MLX not installed?)")
            _planner = None
        
    if _refiner is None:
        logger.info("Initializing MCTS Refiner...")
        # We need a mock stitcher for the evaluator
        class MockStitcher:
            def stitch(self, plan, output_dir):
                pass
                
        evaluator = ExecutionEvaluator(MockStitcher())
        _refiner = MCTSRefiner(evaluator=evaluator, num_simulations=10, max_depth=5)

async def _generate_web_app(query: str, ws: ProjectWorkspace) -> AgentResult:
    """Generate a single-file HTML/JS web app directly."""
    # Since MLX might not be installed, we'll use a basic template or rule-based generation
    # for web apps to avoid the MLX dependency.
    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Web App</title>
    <style>
        body {{ font-family: system-ui, sans-serif; max-width: 800px; margin: 0 auto; padding: 2rem; }}
        .container {{ display: flex; flex-direction: column; gap: 1rem; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>Generated Web App</h1>
        <p>Generated for query: {query}</p>
        <div id="app"></div>
    </div>
    <script>
        console.log("App initialized");
    </script>
</body>
</html>"""

    file_path = ws.root / "index.html"
    file_path.write_text(html_content)
    
    return AgentResult(
        success=True,
        message="Successfully generated index.html",
        file_path=file_path,
        code=html_content,
        action="create"
    )

async def run_hai2_pipeline(query: str, ws: ProjectWorkspace) -> AgentResult:
    """Run the HAI-2.0 pipeline: Synth -> Planner -> Refiner -> Stitcher."""
    
    from engine.router import HAIRouter, TaskType
    router = HAIRouter()
    route = router.classify(query)
    
    if route.task_type == TaskType.WEB:
        return await _generate_web_app(query, ws)
        
    init_pipeline()
    
    if _synth is None or _planner is None:
        return AgentResult(
            success=False,
            message="MLX not installed. Run: python download_model.py",
            action="create"
        )

    
    logger.info(f"Running HAI-2.0 pipeline for query: {query}")
    
    # 1. Spec Synthesis
    logger.info("Phase 1: Synthesizing Spec...")
    spec = _synth.synthesize(query)
    if "error" in spec:
        return AgentResult(success=False, message=f"Failed to synthesize spec: {spec['error']}", action="create")
        
    logger.info(f"Synthesized Spec: {spec.get('name', 'Unknown')}")
    
    # 2. Composition Planning
    logger.info("Phase 2: Planning Composition...")
    # In a real implementation, we would get available patterns from the Forge
    available_patterns = [
        "fastapi_app_init", "fastapi_cors_middleware", "sqlite_db_setup",
        "sqlalchemy_base", "db_dependency", "sqlalchemy_model_todo",
        "pydantic_schema_todo", "crud_todo", "fastapi_routes_todo",
        "fastapi_include_router", "create_tables"
    ]
    
    plan_ids = _planner.plan(spec, available_patterns)
    logger.info(f"Initial Plan: {plan_ids}")
    
    # 3. MCTS Refinement
    logger.info("Phase 3: MCTS Refinement...")
    initial_state = {
        "plan": plan_ids,
        "spec": spec
    }
    
    refined_state = _refiner.refine(initial_state)
    refined_plan_ids = refined_state.get("plan", plan_ids)
    logger.info(f"Refined Plan: {refined_plan_ids}")
    
    # 4. Stitching
    logger.info("Phase 4: Stitching Code...")
    
    # Convert plan IDs to Recipe
    steps = []
    for pid in refined_plan_ids:
        # Try to extract slots from the spec if they exist
        slots = {}
        if "steps" in spec:
            for step in spec["steps"]:
                if step.get("pattern_id") == pid:
                    slots = step.get("slots", {})
                    break
                    
        steps.append(RecipeStep(pattern_id=pid, slots=slots))
        
    recipe = Recipe(name=spec.get("name", "Generated App"), steps=steps)
    
    try:
        # Use the existing stitcher
        output_dir = ws.root
        compose(recipe, str(output_dir))
        
        return AgentResult(
            success=True,
            message=f"Successfully generated {recipe.name} using HAI-2.0 pipeline.\nPatterns used: {', '.join(refined_plan_ids)}",
            file_path=ws.root / "main.py",
            action="create"
        )
    except Exception as e:
        logger.error(f"Stitching failed: {e}")
        return AgentResult(
            success=False,
            message=f"Failed to stitch code: {e}",
            action="create"
        )

async def handle(message: str) -> AgentResult:
    """Main agent entry — unified tool loop for create/fix/run."""
    global _last_file

    if is_blank_message(message):
        return AgentResult(success=False, message="", action="chat")

    intent, payload = parse_intent(message)
    ws = get_workspace()

    from engine.project_kind import recover_habit_tracker_if_corrupted

    if recover_habit_tracker_if_corrupted(ws):
        logger.info("Auto-recovered habit tracker from todo contamination")

    if intent == Intent.OPEN:
        path = sanitize_path(payload if payload not in (".", "") else Path.cwd())
        ws = ProjectWorkspace.open(path)
        set_workspace(ws)
        return AgentResult(success=True, message=f"Opened {ws.root}", action="open")

    if intent == Intent.STATUS:
        files = ws.list_files()
        listing = list_dir(ws)
        return AgentResult(
            success=True,
            message=f"Project: {ws.root}\nFiles: {', '.join(str(f) for f in files) or '(empty)'}",
            action="status",
        )

    if intent == Intent.CHAT:
        from serve.ui import _project_hints

        hints = _project_hints(ws.root)
        hint_lines = "\n".join(f'  "{text}"' for _, text in hints[:4])
        return AgentResult(
            success=False,
            message=f"Type a request.\n{hint_lines}\nOr: run | fix | open . | status",
            action="chat",
        )

    session = load_session(ws)

    if intent == Intent.RUN:
        if payload in ("last", "it", ""):
            if session.last_file and ws.rel_path(session.last_file).exists():
                text = f"run {Path(session.last_file).name}"
            elif _last_file and _last_file.exists():
                text = f"run {_last_file.name}"
            elif ws.list_files():
                text = f"run {ws.list_files()[0]}"
            else:
                return AgentResult(success=False, message="Nothing to run.", action="run")
        else:
            text = message
    elif intent == Intent.FIX:
        text = message
    elif intent in (Intent.CREATE, Intent.REFINE):
        text = message if intent == Intent.REFINE else (payload if payload != message else message)
    else:
        text = message

    # Use the new HAI-2.0 pipeline
    turn = await run_hai2_pipeline(text, ws)

    if turn.file_path:
        _last_file = ws.rel_path(turn.file_path)
        if turn.success:
            save_session(ws, turn.file_path, "swift" if is_swift_path(turn.file_path) else "python")

    return turn

def handle_sync(message: str) -> AgentResult:
    return asyncio.run(handle(message))
