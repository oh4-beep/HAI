from typing import List, Dict, Any
import numpy as np

try:
    from sentence_transformers import SentenceTransformer
except ImportError:
    SentenceTransformer = None

class PatternEmbedder:
    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        if SentenceTransformer is None:
            raise ImportError("sentence-transformers is not installed")
        self.model = SentenceTransformer(model_name)
        
    def embed_patterns(self, patterns: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Embed a list of patterns based on their description and code."""
        if not patterns:
            return []
            
        # Create texts to embed (combining description and code)
        texts = [
            f"{p.get('description', '')}\n\n{p.get('code_template', '')}"
            for p in patterns
        ]
        
        # Generate embeddings
        embeddings = self.model.encode(texts, convert_to_numpy=True)
        
        # Attach embeddings to patterns
        for i, pattern in enumerate(patterns):
            pattern["embedding"] = embeddings[i]
            
        return patterns
