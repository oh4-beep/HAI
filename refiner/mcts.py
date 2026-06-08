import math
import subprocess
import tempfile
import shutil
from pathlib import Path
from dataclasses import dataclass, field
from synth.spec_model import FormalSpec

@dataclass
class MCTSNode:
    recipe: dict
    code_files: dict           # {path: content}
    test_results: dict         # {test_name: pass/fail}
    score: float = 0.0
    visits: int = 0
    parent: object = None
    children: list = field(default_factory=list)
    
    @property
    def ucb1(self) -> float:
        if self.visits == 0:
            return float('inf')
        exploit = self.score / self.visits
        explore = math.sqrt(2 * math.log(self.parent.visits) / self.visits)
        return exploit + explore

class MCTSRefiner:
    """
    Monte Carlo Tree Search over the pattern repair space.
    Each node = a different pattern composition.
    Score = fraction of tests passing.
    Search until all tests pass or budget exhausted.
    """
    
    def __init__(self, pattern_index, stitcher, max_iterations=50, time_budget=30):
        self.index = pattern_index
        self.stitcher = stitcher
        self.max_iterations = max_iterations
        self.time_budget = time_budget  # seconds
    
    def refine(self, initial_recipe: dict, spec: FormalSpec, 
               workspace: str) -> tuple[dict, float]:
        """
        Returns (best_recipe, best_score).
        Score = fraction of spec tests passing.
        """
        import time
        start = time.time()
        
        # Evaluate initial recipe
        initial_files = self.stitcher.compose(initial_recipe)
        initial_score = self._evaluate(initial_files, spec, workspace)
        
        if initial_score == 1.0:
            return initial_recipe, 1.0  # Already perfect
        
        root = MCTSNode(
            recipe=initial_recipe,
            code_files=initial_files,
            test_results={},
            score=initial_score,
            visits=1
        )
        best_node = root
        
        for i in range(self.max_iterations):
            if time.time() - start > self.time_budget:
                break
            
            # Select
            node = self._select(root)
            
            # Expand — generate repair candidates
            repairs = self._propose_repairs(node, spec)
            
            for repair in repairs:
                # Stitch the repair
                new_files = self.stitcher.compose(repair)
                score = self._evaluate(new_files, spec, workspace)
                
                child = MCTSNode(
                    recipe=repair,
                    code_files=new_files,
                    test_results={},
                    score=score,
                    visits=1,
                    parent=node
                )
                node.children.append(child)
                
                if score > best_node.score:
                    best_node = child
                    print(f"  ↑ MCTS improved score: {score:.2f} "
                          f"(iteration {i+1})")
                
                if score == 1.0:
                    return repair, 1.0  # Perfect score, stop
            
            # Backpropagate
            self._backpropagate(node, max(c.score for c in node.children))
        
        return best_node.recipe, best_node.score
    
    def _evaluate(self, code_files: dict, spec: FormalSpec, 
                  workspace: str) -> float:
        """Run spec acceptance tests. Return fraction passing."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # Write code files
            for path, content in code_files.items():
                full_path = Path(tmpdir) / path
                full_path.parent.mkdir(parents=True, exist_ok=True)
                full_path.write_text(content)
            
            # Write acceptance tests
            test_file = Path(tmpdir) / "test_acceptance.py"
            test_content = "\n\n".join(spec.acceptance_tests)
            test_file.write_text(test_content)
            
            # Install dependencies
            subprocess.run(
                ["uv", "pip", "install"] + spec.constraints,
                capture_output=True, cwd=tmpdir
            )
            
            # Run tests
            result = subprocess.run(
                ["python", "-m", "pytest", str(test_file), 
                 "--tb=no", "-q", "--timeout=10"],
                capture_output=True, text=True, 
                timeout=60, cwd=tmpdir
            )
            
            # Parse results
            output = result.stdout
            if "passed" in output:
                import re
                match = re.search(r'(\d+) passed', output)
                total_match = re.search(r'(\d+) passed.*?(\d+) failed', output)
                passed = int(match.group(1)) if match else 0
                failed = int(total_match.group(2)) if total_match else 0
                total = passed + failed
                return passed / total if total > 0 else 0.0
            return 0.0
    
    def _propose_repairs(self, node: MCTSNode, 
                         spec: FormalSpec) -> list[dict]:
        """Generate 5 repair candidates via pattern swaps."""
        repairs = []
        recipe = node.recipe
        
        for file_spec in recipe.get("files", []):
            for i, pattern_use in enumerate(file_spec.get("patterns", [])):
                # Find similar patterns to swap in
                similar = self.index.search(
                    pattern_use["id"].replace("_", " "), 
                    top_k=5
                )
                for alt in similar:
                    if alt.id != pattern_use["id"]:
                        new_recipe = self._swap_pattern(
                            recipe, file_spec["path"], i, alt
                        )
                        repairs.append(new_recipe)
                        if len(repairs) >= 5:
                            return repairs
        return repairs
    
    def _select(self, node: MCTSNode) -> MCTSNode:
        """UCB1 selection."""
        while node.children:
            node = max(node.children, key=lambda n: n.ucb1)
        return node
    
    def _backpropagate(self, node: MCTSNode, score: float):
        while node:
            node.visits += 1
            node.score = max(node.score, score)
            node = node.parent
    
    def _swap_pattern(self, recipe, file_path, pattern_idx, new_pattern):
        import copy
        new_recipe = copy.deepcopy(recipe)
        for f in new_recipe["files"]:
            if f["path"] == file_path:
                f["patterns"][pattern_idx] = {
                    "id": new_pattern.id,
                    "slots": new_pattern.slots
                }
        return new_recipe
