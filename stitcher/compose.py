import os
from collections import defaultdict
from forge.index import PatternIndex

class Stitcher:
    def __init__(self, pattern_index: PatternIndex):
        self.index = pattern_index
        
    def compose(self, recipe: dict) -> dict:
        """
        Takes a recipe and returns a dict of {file_path: file_content}.
        """
        file_snippets = defaultdict(list)
        
        # We need to fetch pattern code from the index
        import sqlite3
        conn = sqlite3.connect(self.index.db_path)
        
        for file_spec in recipe.get("files", []):
            target_path = file_spec.get("path")
            
            for pattern_use in file_spec.get("patterns", []):
                pattern_id = pattern_use.get("id")
                slots = pattern_use.get("slots", {})
                
                # Fetch pattern from DB
                row = conn.execute("SELECT code FROM patterns WHERE id = ?", (pattern_id,)).fetchone()
                if not row:
                    continue
                    
                code_template = row[0]
                
                # Format the code template with the provided slots
                try:
                    code = code_template.format(**slots)
                except KeyError:
                    # If slots are missing, just use the raw template
                    code = code_template
                    
                file_snippets[target_path].append(code)
                
        # Resolve conflicts and combine
        result = {}
        for file_path, snippets in file_snippets.items():
            if file_path.endswith(".py"):
                # Basic conflict resolution for Python
                from .conflict_resolution import resolve_conflicts
                try:
                    final_code = resolve_conflicts(snippets)
                except Exception:
                    final_code = "\n\n".join(snippets)
            else:
                final_code = "\n\n".join(snippets)
                
            result[file_path] = final_code
            
        return result
