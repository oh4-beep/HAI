import json
from typing import List, Dict, Any, Optional

try:
    import mlx.core as mx
    from mlx_lm import load, generate
except ImportError:
    mx = None

class CompositionPlanner:
    def __init__(self, model_path: str = "Qwen/Qwen2.5-0.5B-Instruct"):
        """
        Initialize the Composition Planner.
        This model takes a high-level spec and outputs an ordered list of pattern IDs.
        """
        self.model_path = model_path
        self.model = None
        self.tokenizer = None
        
    def load(self, adapter_path: Optional[str] = None):
        if mx is None:
            print("MLX is not installed. Running in simulation mode.")
            return
            
        self.model, self.tokenizer = load(self.model_path, adapter_path=adapter_path)
        
    def plan(self, spec: Dict[str, Any], available_patterns: List[str]) -> List[str]:
        """
        Generate a plan (list of pattern IDs) based on the spec.
        In a real implementation, we would use constrained decoding (e.g., outlines or grammar-based generation)
        to ensure the model only outputs valid pattern IDs from `available_patterns`.
        """
        if self.model is None:
            # Simulation mode
            # Extract pattern IDs from the spec if they exist, otherwise return some defaults
            if "steps" in spec:
                return [step["pattern_id"] for step in spec["steps"]]
            return ["fastapi_app_init", "fastapi_cors_middleware"]
            
        spec_str = json.dumps(spec, indent=2)
        patterns_str = ", ".join(available_patterns)
        
        prompt = f"<|im_start|>system\nYou are a Composition Planner. Given a formal specification and a list of available pattern IDs, output a JSON array of pattern IDs that should be composed to fulfill the spec.<|im_end|>\n<|im_start|>user\nSpec:\n{spec_str}\n\nAvailable Patterns: {patterns_str}<|im_end|>\n<|im_start|>assistant\n["
        
        # We start the assistant response with "[" to force a JSON array
        response = generate(self.model, self.tokenizer, prompt=prompt, max_tokens=256, temp=0.1)
        
        try:
            # Reconstruct the array
            json_str = "[" + response[:response.find("]") + 1]
            return json.loads(json_str)
        except Exception as e:
            print(f"Failed to parse plan: {e}")
            # Fallback to extracting from spec
            if "steps" in spec:
                return [step["pattern_id"] for step in spec["steps"]]
            return []
