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

from synth.spec_model import SpecSynthesizer
from planner.composition_model import CompositionPlanner  
from stitcher.compose import Stitcher
from refiner.mcts import MCTSRefiner
from forge.index import PatternIndex

@dataclass(frozen=True)
class AgentResult:
    success: bool
    message: str
    file_path: Path | None = None
    code: str = ""
    action: str = ""
    score: float = 0.0
    files: list[str] = None
    workspace: str = ""

_workspace: ProjectWorkspace | None = None
_last_file: Path | None = None
_hai_agent = None

def get_workspace() -> ProjectWorkspace:
    global _workspace
    if _workspace is not None:
        return _workspace
    return ProjectWorkspace.current()

def set_workspace(ws: ProjectWorkspace) -> None:
    global _workspace
    _workspace = ws

class HAIAgent:
    """
    Real HAI-2.0 pipeline:
    prompt → spec → recipe → stitch → verify → MCTS refine → done
    """
    
    def __init__(self, model_path: str = "Qwen/Qwen2.5-Coder-1.5B-Instruct", library_db: str = "forge/library.db"):
        print("Loading HAI-2.0...")
        try:
            from mlx_lm import load
            self.model, self.tokenizer = load(model_path)
            self.mlx_available = True
        except ImportError:
            print("MLX not installed. Run: python download_model.py")
            self.mlx_available = False
            self.model = None
            self.tokenizer = None
            
        # Ensure the library DB directory exists
        Path(library_db).parent.mkdir(parents=True, exist_ok=True)
        
        self.index = PatternIndex(library_db)
        self.synth = SpecSynthesizer(model=self.model, tokenizer=self.tokenizer)
        self.planner = CompositionPlanner(self.model, self.tokenizer, self.index)
        self.stitcher = Stitcher(self.index)
        self.refiner = MCTSRefiner(self.index, self.stitcher)
        print(f"Ready. Pattern library: {self.index.count()} verified patterns")
    
    async def handle(self, task: str, workspace: str) -> AgentResult:
        if not self.mlx_available:
            return AgentResult(
                success=False,
                message="MLX model not loaded. Run: python download_model.py",
                action="create"
            )
            
        print(f"\n[1/5] Synthesizing spec for: {task}")
        spec = self.synth.synthesize(task)
        print(f"      Generated {len(spec.acceptance_tests)} acceptance tests")
        
        print(f"\n[2/5] Planning composition...")
        recipe = self.planner.plan(spec, task)
        print(f"      Recipe: {len(recipe.get('files', []))} files")
        
        print(f"\n[3/5] Stitching code from patterns...")
        code_files = self.stitcher.compose(recipe)
        for path in code_files:
            print(f"      → {path}")
        
        print(f"\n[4/5] Running acceptance tests...")
        initial_score = self.refiner._evaluate(code_files, spec, workspace)
        print(f"      Initial score: {initial_score:.1%}")
        
        if initial_score < 1.0:
            print(f"\n[5/5] MCTS refinement (budget: 30s)...")
            best_recipe, final_score = self.refiner.refine(
                recipe, spec, workspace
            )
            code_files = self.stitcher.compose(best_recipe)
            print(f"      Final score: {final_score:.1%}")
        else:
            final_score = initial_score
            print(f"\n[5/5] All tests pass — no refinement needed ✓")
        
        # Write files to workspace
        for path, content in code_files.items():
            full_path = Path(workspace) / path
            full_path.parent.mkdir(parents=True, exist_ok=True)
            full_path.write_text(content)
            
        file_path = None
        if code_files:
            file_path = Path(workspace) / list(code_files.keys())[0]
        
        return AgentResult(
            success=final_score > 0.8,
            message=f"Successfully generated code. Final score: {final_score:.1%}",
            file_path=file_path,
            code=list(code_files.values())[0] if code_files else "",
            action="create",
            files=list(code_files.keys()),
            score=final_score,
            workspace=workspace
        )

async def _generate_web_app(query: str, ws: ProjectWorkspace) -> AgentResult:
    """Generate a single-file HTML/JS web app directly using the model."""
    try:
        from mlx_lm import load, generate as mlx_generate
        model, tokenizer = load("mlx-community/Qwen2.5-Coder-1.5B-Instruct-4bit")
    except ImportError:
        return AgentResult(
            success=False,
            message="MLX not installed. Run: python download_model.py",
            action="create"
        )
        
    prompt = f"""<|im_start|>system
You are an expert frontend developer. Create a single-file HTML web app that satisfies the user's request.
Include all CSS within <style> tags and all JavaScript within <script> tags.
Do not use external frameworks like React or Vue unless requested, stick to vanilla HTML/CSS/JS.
Output ONLY the raw HTML code, starting with <!DOCTYPE html>. Do not use markdown code blocks.<|im_end|>
<|im_start|>user
{query}<|im_end|>
<|im_start|>assistant
<!DOCTYPE html>"""

    print(f"\nGenerating single-file web app for: {query}")
    output = mlx_generate(
        model, tokenizer,
        prompt=prompt,
        max_tokens=4096
    )
    
    html_content = "<!DOCTYPE html>" + output
    
    # Clean up markdown code blocks if the model still outputs them
    if html_content.endswith("```"):
        html_content = html_content[:-3]
    if html_content.endswith("<|im_end|>"):
        html_content = html_content[:-10]
    html_content = html_content.strip()
    
    file_path = ws.root / "index.html"
    file_path.write_text(html_content)
    
    return AgentResult(
        success=True,
        message="Successfully generated index.html",
        file_path=file_path,
        code=html_content,
        action="create"
    )

async def handle(message: str) -> AgentResult:
    """Main agent entry — unified tool loop for create/fix/run."""
    global _last_file, _hai_agent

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

    # Check if web task
    from engine.router import HAIRouter, TaskType
    router = HAIRouter()
    route = router.classify(text)
    
    if route.task_type == TaskType.WEB:
        turn = await _generate_web_app(text, ws)
    else:
        # Use the new HAI-2.0 pipeline
        if _hai_agent is None:
            _hai_agent = HAIAgent()
        turn = await _hai_agent.handle(text, str(ws.root))

    if turn.file_path:
        _last_file = ws.rel_path(turn.file_path)
        if turn.success:
            save_session(ws, str(turn.file_path), "swift" if is_swift_path(turn.file_path) else "python")

    return turn

def handle_sync(message: str) -> AgentResult:
    return asyncio.run(handle(message))
