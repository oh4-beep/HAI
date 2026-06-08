from mlx_lm import generate as mlx_generate
from synth.spec_model import FormalSpec
from forge.index import PatternIndex

PLANNER_PROMPT = """You are HAI's composition planner.

Task spec:
{spec}

Available verified patterns (these are pre-tested and work):
{patterns}

Produce a recipe: an ordered list of files and which patterns to use for each.
Each pattern slot value must be filled in concretely.

Output ONLY valid JSON:
{{
  "files": [
    {{
      "path": "main.py",
      "patterns": [
        {{"id": "pattern_id_here", "slots": {{"key": "value"}}}}
      ]
    }}
  ]
}}

Recipe:"""

class CompositionPlanner:
    def __init__(self, model, tokenizer, pattern_index: PatternIndex):
        self.model = model
        self.tokenizer = tokenizer  
        self.index = pattern_index
    
    def plan(self, spec: FormalSpec, task: str) -> dict:
        # Search for relevant patterns
        relevant_patterns = self.index.search(task, top_k=15)
        patterns_str = "\n".join([
            f"- {p.id}: {p.description} (slots: {p.slots})"
            for p in relevant_patterns
        ])
        
        prompt = PLANNER_PROMPT.format(
            spec=str(spec),
            patterns=patterns_str
        )
        
        output = mlx_generate(
            self.model, self.tokenizer,
            prompt=prompt, max_tokens=1024
        )
        
        import json, re
        json_match = re.search(r'\{.*\}', output, re.DOTALL)
        return json.loads(json_match.group())
