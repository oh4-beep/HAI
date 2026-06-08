import json
import os
from typing import List, Dict, Any, Optional

try:
    import mlx.core as mx
    import mlx.nn as nn
    from mlx_lm import load, generate
    from mlx_lm.tuner import train, TrainingArgs
    from mlx_lm.tuner.lora import LoRALinear
except ImportError:
    mx = None
    nn = None

class SpecSynthesizer:
    def __init__(self, model_path: str = "Qwen/Qwen2.5-0.5B-Instruct"):
        """
        Initialize the Spec Synthesizer.
        We use a ~500M parameter model (like Qwen2.5-0.5B) as a proxy for the ~300M model.
        """
        self.model_path = model_path
        self.model = None
        self.tokenizer = None
        
    def load(self, adapter_path: Optional[str] = None):
        if mx is None:
            print("MLX is not installed. Running in simulation mode.")
            return
            
        self.model, self.tokenizer = load(self.model_path, adapter_path=adapter_path)
        
    def synthesize(self, nl_query: str) -> Dict[str, Any]:
        """Convert natural language into a formal spec."""
        if self.model is None:
            # Simulation mode
            return {
                "name": "Simulated Recipe",
                "steps": [
                    {"pattern_id": "fastapi_app_init", "slots": {"app_title": "My App"}},
                    {"pattern_id": "fastapi_cors_middleware", "slots": {}}
                ]
            }
            
        prompt = f"<|im_start|>system\nYou are a Spec Synthesizer. Convert the user's request into a JSON formal specification (Recipe).<|im_end|>\n<|im_start|>user\n{nl_query}<|im_end|>\n<|im_start|>assistant\n"
        
        response = generate(self.model, self.tokenizer, prompt=prompt, max_tokens=512, temp=0.1)
        
        try:
            # Try to parse the response as JSON
            # In a real scenario, we would use constrained decoding to ensure valid JSON
            start_idx = response.find("{")
            end_idx = response.rfind("}") + 1
            if start_idx != -1 and end_idx != 0:
                json_str = response[start_idx:end_idx]
                return json.loads(json_str)
            return {"error": "Failed to parse JSON", "raw": response}
        except Exception as e:
            return {"error": str(e), "raw": response}
