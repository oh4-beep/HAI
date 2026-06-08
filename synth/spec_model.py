from mlx_lm import load, generate as mlx_generate
from dataclasses import dataclass

@dataclass
class FormalSpec:
    acceptance_tests: list[str]   # actual pytest test function strings
    interface: dict               # {"POST /todos": "201", "GET /todos": "200"}
    constraints: list[str]        # ["FastAPI", "SQLite", "JWT auth"]
    file_structure: list[str]     # ["main.py", "models.py", "tests/test_api.py"]

SPEC_PROMPT = """You are a senior engineer. Convert this task into a formal spec.

Task: {task}

Output ONLY valid JSON in this exact format:
{{
  "acceptance_tests": [
    "def test_can_create_item(): ...",
    "def test_can_list_items(): ..."
  ],
  "interface": {{
    "POST /items": "201",
    "GET /items": "200"
  }},
  "constraints": ["FastAPI", "SQLite"],
  "file_structure": ["main.py", "models.py"]
}}

JSON:"""

class SpecSynthesizer:
    def __init__(self, model=None, tokenizer=None, model_path: str = "Qwen/Qwen2.5-Coder-1.5B-Instruct"):
        if model is None or tokenizer is None:
            self.model, self.tokenizer = load(model_path)
        else:
            self.model = model
            self.tokenizer = tokenizer
    
    def synthesize(self, task: str) -> FormalSpec:
        prompt = SPEC_PROMPT.format(task=task)
        output = mlx_generate(
            self.model, self.tokenizer,
            prompt=prompt,
            max_tokens=512
        )
        # Parse JSON from output
        import json, re
        json_match = re.search(r'\{.*\}', output, re.DOTALL)
        if not json_match:
            raise ValueError(f"Spec synthesizer failed to produce JSON: {output}")
        data = json.loads(json_match.group())
        return FormalSpec(**data)
