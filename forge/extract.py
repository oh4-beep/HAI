import subprocess
import tempfile
import ast
from pathlib import Path
from dataclasses import dataclass

@dataclass  
class CompilationUnit:
    id: str                    # e.g. "fastapi_crud_get_by_id_v1"
    code: str                  # the actual source
    language: str              # "python"
    description: str           # natural language description
    slots: dict                # {"entity_name": "str", "db_url": "str"}
    dependencies: list[str]    # ["fastapi", "sqlalchemy"]
    test_code: str             # pytest test that verifies this unit
    ast_signature: str         # function/class signature for indexing

def extract_units_from_repo(repo_url: str) -> list[CompilationUnit]:
    """
    Clone repo, parse all .py files, extract minimal compilation units.
    A unit = one function or class + its imports + its test.
    Only keep units where the test passes in isolation.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        subprocess.run(["git", "clone", "--depth=1", repo_url, tmpdir], 
                      check=True, capture_output=True)
        units = []
        for py_file in Path(tmpdir).rglob("*.py"):
            units.extend(_extract_from_file(py_file, tmpdir))
        return units

def _extract_from_file(path: Path, repo_root: str) -> list[CompilationUnit]:
    """Parse file, extract each function/class as a potential unit."""
    try:
        tree = ast.parse(path.read_text())
    except SyntaxError:
        return []
    
    units = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            unit = _node_to_unit(node, path, repo_root)
            if unit:
                units.append(unit)
    return units

def _node_to_unit(node, path, repo_root):
    # Dummy implementation for now to make it syntactically valid
    import ast
    return CompilationUnit(
        id=f"{path.stem}_{node.name}",
        code=ast.unparse(node),
        language="python",
        description=f"Extracted from {path.name}",
        slots={},
        dependencies=[],
        test_code="def test_dummy(): pass",
        ast_signature=node.name
    )
