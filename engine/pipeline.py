import asyncio
import subprocess
import tempfile
from pathlib import Path
from dataclasses import dataclass

@dataclass
class PipelineResult:
    success: bool
    files: dict          # {path: content}
    tests_passed: int
    tests_total: int
    score: float
    stage_reached: int   # 1-4, how far we got
    error: str = None

class MultiStagePipeline:
    """
    Four-stage compiler-like pipeline:
    
    Stage 1 — PLAN: spec synthesis + pattern retrieval
    Stage 2 — GENERATE: pattern composition + stitching  
    Stage 3 — VERIFY: run synthesized tests
    Stage 4 — REFINE: MCTS repair if tests fail
    
    Each stage validates before passing to the next.
    Short-circuit: if stage N produces perfect output, skip N+1.
    """
    
    def __init__(self, agent):
        self.agent = agent
        self.synth = agent.synth
        self.planner = agent.planner
        self.stitcher = agent.stitcher
        self.refiner = agent.refiner
        self.retrieval = agent.index # HNSW index
    
    async def run(self, task: str, workspace: str,
                  verbose: bool = True) -> PipelineResult:
        
        def log(msg): 
            if verbose: print(msg)
        
        # ── Stage 1: PLAN ──────────────────────────────────────────
        log("\n┌─ Stage 1: Planning")
        
        # Synthesize formal spec
        spec = self.synth.synthesize(task)
        log(f"│  Spec: {len(spec.acceptance_tests)} tests, "
            f"{len(spec.constraints)} constraints")
        
        # Retrieve relevant patterns from HNSW index
        # We need to adapt the search method call since HNSW search signature might be slightly different
        try:
            patterns = self.retrieval.search(task, top_k=20)
        except TypeError:
            # Fallback for old PatternIndex
            patterns = self.retrieval.search(task, top_k=20)
            
        log(f"│  Retrieved: {len(patterns)} relevant patterns")
        log(f"└─ Plan ready\n")
        
        # ── Stage 2: GENERATE ──────────────────────────────────────
        log("┌─ Stage 2: Generating")
        
        # Plan composition
        # We need to pass patterns to planner.plan if it expects it, or just use the old signature
        try:
            recipe = self.planner.plan(spec, task, patterns)
        except TypeError:
            recipe = self.planner.plan(spec, task)
            
        log(f"│  Recipe: {len(recipe.get('files', []))} files planned")
        
        # Stitch code from patterns
        code_files = self.stitcher.compose(recipe)
        for path in code_files:
            log(f"│  → {path} ({len(code_files[path])} chars)")
        log(f"└─ Generation complete\n")
        
        # ── Stage 3: VERIFY ────────────────────────────────────────
        log("┌─ Stage 3: Verifying")
        
        initial_score = await self._run_tests(code_files, spec, workspace)
        log(f"│  Initial score: {initial_score:.1%}")
        
        if initial_score == 1.0:
            log(f"└─ All tests pass — skipping refinement ✓\n")
            self._write_files(code_files, workspace)
            return PipelineResult(
                success=True, files=code_files,
                tests_passed=len(spec.acceptance_tests),
                tests_total=len(spec.acceptance_tests),
                score=1.0, stage_reached=3
            )
        
        log(f"└─ {1-initial_score:.0%} tests failing — entering refinement\n")
        
        # ── Stage 4: REFINE ────────────────────────────────────────
        log("┌─ Stage 4: MCTS Refinement")
        
        try:
            best_recipe, final_score = self.refiner.refine(
                recipe, spec, workspace,
                verbose=verbose
            )
        except TypeError:
            best_recipe, final_score = self.refiner.refine(
                recipe, spec, workspace
            )
        
        final_files = self.stitcher.compose(best_recipe)
        log(f"└─ Final score: {final_score:.1%}\n")
        
        self._write_files(final_files, workspace)
        
        n_tests = len(spec.acceptance_tests)
        n_passed = int(final_score * n_tests)
        
        return PipelineResult(
            success=final_score >= 0.8,
            files=final_files,
            tests_passed=n_passed,
            tests_total=n_tests,
            score=final_score,
            stage_reached=4
        )
    
    async def _run_tests(self, code_files: dict, 
                          spec, workspace: str) -> float:
        """Write files to temp dir and run acceptance tests."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # Write code
            for path, content in code_files.items():
                full_path = Path(tmpdir) / path
                full_path.parent.mkdir(parents=True, exist_ok=True)
                full_path.write_text(content)
            
            # Write tests
            test_file = Path(tmpdir) / "test_acceptance.py"
            test_file.write_text("\n\n".join(spec.acceptance_tests))
            
            # Install deps
            if spec.constraints:
                subprocess.run(
                    ["pip", "install", "--quiet"] + spec.constraints,
                    capture_output=True
                )
            
            # Run
            result = subprocess.run(
                ["python", "-m", "pytest", str(test_file),
                 "--tb=no", "-q", "--timeout=10"],
                capture_output=True, text=True,
                timeout=60, cwd=tmpdir
            )
            
            return self._parse_test_score(result.stdout)
    
    def _parse_test_score(self, output: str) -> float:
        import re
        passed = re.search(r'(\d+) passed', output)
        failed = re.search(r'(\d+) failed', output)
        p = int(passed.group(1)) if passed else 0
        f = int(failed.group(1)) if failed else 0
        total = p + f
        return p / total if total > 0 else 0.0
    
    def _write_files(self, files: dict, workspace: str):
        for path, content in files.items():
            full_path = Path(workspace) / path
            full_path.parent.mkdir(parents=True, exist_ok=True)
            full_path.write_text(content)