import os
from typing import List, Dict, Any
from .extractor import extract_from_directory
from .embedder import PatternEmbedder
from .indexer import PatternIndexer

class ForgePipeline:
    def __init__(self, db_path: str = "patterns.db", index_path: str = "patterns.faiss"):
        self.embedder = PatternEmbedder()
        self.indexer = PatternIndexer(db_path=db_path, index_path=index_path)
        
    def process_directory(self, dir_path: str):
        """Extract, embed, and index patterns from a directory."""
        print(f"Extracting patterns from {dir_path}...")
        patterns = extract_from_directory(dir_path)
        print(f"Extracted {len(patterns)} patterns.")
        
        if not patterns:
            return
            
        print("Embedding patterns...")
        patterns_with_embeddings = self.embedder.embed_patterns(patterns)
        
        print("Indexing patterns...")
        self.indexer.add_patterns(patterns_with_embeddings)
        print("Done.")
        
    def search(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        """Search for patterns using a natural language query."""
        query_embedding = self.embedder.model.encode(query, convert_to_numpy=True)
        return self.indexer.search(query_embedding, k=k)

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        pipeline = ForgePipeline()
        pipeline.process_directory(sys.argv[1])
    else:
        print("Usage: python -m forge.pipeline <directory_to_process>")
