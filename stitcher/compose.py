import os
from collections import defaultdict
from .schema import Recipe
from .patterns import PATTERN_DICT
from .conflict_resolution import resolve_conflicts

def compose(recipe: Recipe, output_dir: str):
    """
    Takes a Recipe and generates the corresponding files in output_dir.
    """
    os.makedirs(output_dir, exist_ok=True)
    
    # Group snippets by target file
    file_snippets = defaultdict(list)
    
    for step in recipe.steps:
        pattern = PATTERN_DICT.get(step.pattern_id)
        if not pattern:
            raise ValueError(f"Pattern {step.pattern_id} not found")
            
        # Format the code template with the provided slots
        try:
            code = pattern.code_template.format(**step.slots)
        except KeyError as e:
            raise ValueError(f"Missing slot {e} for pattern {step.pattern_id}")
            
        # Format the target path (in case it uses slots)
        try:
            target_path = pattern.target_path.format(**step.slots)
        except KeyError as e:
            raise ValueError(f"Missing slot {e} for pattern target_path {pattern.target_path}")
            
        file_snippets[target_path].append(code)
        
    # Resolve conflicts and write files
    for file_path, snippets in file_snippets.items():
        full_path = os.path.join(output_dir, file_path)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        
        if file_path.endswith(".py"):
            final_code = resolve_conflicts(snippets)
        else:
            final_code = "\n".join(snippets)
            
        with open(full_path, "w") as f:
            f.write(final_code)
            
    return list(file_snippets.keys())
