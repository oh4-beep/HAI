from pydantic import BaseModel, Field
from typing import Dict, List, Optional, Any

class Pattern(BaseModel):
    id: str
    description: str
    code_template: str
    slot_types: Dict[str, str] = Field(default_factory=dict)
    dependencies: List[str] = Field(default_factory=list)
    pattern_deps: List[str] = Field(default_factory=list)
    tests_template: Optional[str] = None
    
    # Path where this pattern's code should be placed (e.g. "main.py", "models.py")
    # Can also be a template string like "{app_name}/main.py"
    target_path: str = "main.py"

class RecipeStep(BaseModel):
    pattern_id: str
    slots: Dict[str, Any] = Field(default_factory=dict)

class Recipe(BaseModel):
    name: str
    steps: List[RecipeStep]
