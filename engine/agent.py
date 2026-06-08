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

from engine.pipeline import MultiStagePipeline
from retrieval.hnsw_index import HNSWCodeIndex

class HAIAgent:
    """
    Real HAI-3.0 pipeline:
    prompt → spec → recipe → stitch → verify → MCTS refine → done
    """
    
    def __init__(self, model_path: str = "deepseek-ai/deepseek-coder-1.3b-instruct", adapter_path: str = "models/hai-3.0-final", library_db: str = "retrieval/library"):
        print("Loading HAI-3.0...")
        try:
            from mlx_lm import load
            import os
            from pathlib import Path
            import numpy as np
            
            if Path(adapter_path).exists():
                abs_adapter_path = adapter_path
            else:
                abs_adapter_path = f"/Users/Hillel/Coding/AI Stuff/HAI/{adapter_path}"
                
            self.model, self.tokenizer = load(model_path, adapter_path=abs_adapter_path)
            
            # Load MiLo/SparseGPT quantized weights if they exist
            quantized_path = Path(abs_adapter_path).parent / "hai-3.0-sparse" / "quantized_layers.npy"
            if not quantized_path.exists():
                quantized_path = Path(abs_adapter_path).parent / "hai-3.0-milo-3bit" / "quantized_layers.npy"
                
            if quantized_path.exists():
                print(f"Loading quantized weights from {quantized_path}...")
                from quantization.milo import MiLoLinear
                quant_data = np.load(str(quantized_path), allow_pickle=True).item()
                
                # Replace linear layers with MiLoLinear
                for name, module in list(self.model.named_modules()):
                    if name in quant_data:
                        if hasattr(module, 'linear'):
                            # It's a LoRALinear wrapper, replace the inner linear
                            module.linear = MiLoLinear(quant_data[name])
                        else:
                            # It's a standard layer, replace it in the parent
                            parent_path = name.rsplit('.', 1)
                            if len(parent_path) == 2:
                                parent_name, child_name = parent_path
                                parent = self.model
                                for part in parent_name.split('.'):
                                    if part.isdigit():
                                        parent = parent[int(part)]
                                    else:
                                        parent = getattr(parent, part)
                                
                                if child_name.isdigit():
                                    parent[int(child_name)] = MiLoLinear(quant_data[name])
                                else:
                                    setattr(parent, child_name, MiLoLinear(quant_data[name]))
                            else:
                                setattr(self.model, name, MiLoLinear(quant_data[name]))
                            
            self.mlx_available = True
        except ImportError:
            print("MLX not installed. Run: python download_model.py")
            self.mlx_available = False
            self.model = None
            self.tokenizer = None
            
        # Ensure the library DB directory exists
        if Path(library_db).parent.exists():
            abs_library_db = library_db
        else:
            abs_library_db = f"/Users/Hillel/Coding/AI Stuff/HAI/{library_db}"
            
        Path(abs_library_db).mkdir(parents=True, exist_ok=True)
        
        self.index = HNSWCodeIndex(abs_library_db)
        self.synth = SpecSynthesizer(model=self.model, tokenizer=self.tokenizer)
        self.planner = CompositionPlanner(self.model, self.tokenizer, self.index)
        self.stitcher = Stitcher(self.index)
        self.refiner = MCTSRefiner(self.index, self.stitcher)
        self.pipeline = MultiStagePipeline(self)
        print(f"Ready. Pattern library: {self.index.size} verified patterns")
    
    async def handle(self, task: str, workspace: str) -> AgentResult:
        if not self.mlx_available:
            return AgentResult(
                success=False,
                message="MLX model not loaded. Run: python download_model.py",
                action="create"
            )
            
        result = await self.pipeline.run(task, workspace)
        
        file_path = None
        if result.files:
            file_path = Path(workspace) / list(result.files.keys())[0]
        
        return AgentResult(
            success=result.success,
            message=f"Successfully generated code. Final score: {result.score:.1%}",
            file_path=file_path,
            code=list(result.files.values())[0] if result.files else "",
            action="create",
            files=list(result.files.keys()),
            score=result.score,
            workspace=workspace
        )

async def _generate_web_app(query: str, ws: ProjectWorkspace) -> AgentResult:
    """Generate a single-file HTML/JS web app directly using the model."""
    try:
        from mlx_lm import load, generate as mlx_generate
        import os
        from pathlib import Path
        
        # Try cwd first, then fallback to absolute path for testing
        if Path("models/hai-3.0-final").exists():
            adapter_path = "models/hai-3.0-final"
        else:
            adapter_path = "/Users/Hillel/Coding/AI Stuff/HAI/models/hai-3.0-final"
            
        model, tokenizer = load("deepseek-ai/deepseek-coder-1.3b-instruct", adapter_path=adapter_path)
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
