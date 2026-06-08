import ast
import os
from typing import List, Dict, Any

def extract_python_patterns(file_path: str) -> List[Dict[str, Any]]:
    """Extract functions and classes from a Python file as patterns."""
    with open(file_path, "r", encoding="utf-8") as f:
        source = f.read()
    
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    patterns = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            # Extract the source code for the node
            # ast.get_source_segment is available in Python 3.8+
            code = ast.get_source_segment(source, node)
            if not code:
                continue
            
            docstring = ast.get_docstring(node) or ""
            
            pattern_id = f"{os.path.basename(file_path)}_{node.name}"
            
            patterns.append({
                "id": pattern_id,
                "description": docstring if docstring else f"Extracted {node.name}",
                "code_template": code,
                "target_path": os.path.basename(file_path),
                "type": type(node).__name__
            })
            
    return patterns

def extract_from_directory(dir_path: str) -> List[Dict[str, Any]]:
    """Extract patterns from all Python files in a directory."""
    all_patterns = []
    for root, _, files in os.walk(dir_path):
        for file in files:
            if file.endswith(".py"):
                file_path = os.path.join(root, file)
                patterns = extract_python_patterns(file_path)
                all_patterns.extend(patterns)
    return all_patterns
