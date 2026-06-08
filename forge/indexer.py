import sqlite3
import json
import os
from typing import List, Dict, Any, Tuple
import numpy as np

try:
    import faiss
except ImportError:
    faiss = None

class PatternIndexer:
    def __init__(self, db_path: str = "patterns.db", index_path: str = "patterns.faiss", embedding_dim: int = 384):
        if faiss is None:
            raise ImportError("faiss is not installed")
            
        self.db_path = db_path
        self.index_path = index_path
        self.embedding_dim = embedding_dim
        
        self._init_db()
        self._init_index()
        
    def _init_db(self):
        """Initialize SQLite database for storing pattern metadata."""
        self.conn = sqlite3.connect(self.db_path)
        cursor = self.conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS patterns (
                id TEXT PRIMARY KEY,
                description TEXT,
                code_template TEXT,
                target_path TEXT,
                metadata TEXT
            )
        ''')
        self.conn.commit()
        
    def _init_index(self):
        """Initialize FAISS index for storing embeddings."""
        if os.path.exists(self.index_path):
            self.index = faiss.read_index(self.index_path)
        else:
            self.index = faiss.IndexFlatL2(self.embedding_dim)
            # We need an ID map to map FAISS integer IDs to our string IDs
            self.index = faiss.IndexIDMap(self.index)
            
    def _get_next_id(self) -> int:
        """Get the next available integer ID for FAISS."""
        cursor = self.conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM patterns")
        return cursor.fetchone()[0]
        
    def add_patterns(self, patterns: List[Dict[str, Any]]):
        """Add patterns to the database and index."""
        if not patterns:
            return
            
        cursor = self.conn.cursor()
        
        embeddings = []
        ids = []
        
        start_id = self._get_next_id()
        
        for i, pattern in enumerate(patterns):
            # Store in SQLite
            metadata = {k: v for k, v in pattern.items() if k not in ["id", "description", "code_template", "target_path", "embedding"]}
            
            cursor.execute('''
                INSERT OR REPLACE INTO patterns (id, description, code_template, target_path, metadata)
                VALUES (?, ?, ?, ?, ?)
            ''', (
                pattern["id"],
                pattern.get("description", ""),
                pattern.get("code_template", ""),
                pattern.get("target_path", ""),
                json.dumps(metadata)
            ))
            
            # Prepare for FAISS
            if "embedding" in pattern:
                embeddings.append(pattern["embedding"])
                ids.append(start_id + i)
                
                # Store the mapping from int ID to string ID in metadata
                cursor.execute('''
                    INSERT OR REPLACE INTO patterns (id, description, code_template, target_path, metadata)
                    VALUES (?, ?, ?, ?, ?)
                ''', (
                    pattern["id"],
                    pattern.get("description", ""),
                    pattern.get("code_template", ""),
                    pattern.get("target_path", ""),
                    json.dumps({"faiss_id": start_id + i, **metadata})
                ))
                
        self.conn.commit()
        
        # Add to FAISS
        if embeddings:
            emb_array = np.array(embeddings).astype('float32')
            id_array = np.array(ids).astype('int64')
            self.index.add_with_ids(emb_array, id_array)
            faiss.write_index(self.index, self.index_path)
            
    def search(self, query_embedding: np.ndarray, k: int = 5) -> List[Dict[str, Any]]:
        """Search for the most similar patterns."""
        if self.index.ntotal == 0:
            return []
            
        query_embedding = np.array([query_embedding]).astype('float32')
        distances, indices = self.index.search(query_embedding, k)
        
        results = []
        cursor = self.conn.cursor()
        
        for i, faiss_id in enumerate(indices[0]):
            if faiss_id == -1:
                continue
                
            # Find the string ID from the metadata
            cursor.execute("SELECT id, description, code_template, target_path, metadata FROM patterns WHERE json_extract(metadata, '$.faiss_id') = ?", (int(faiss_id),))
            row = cursor.fetchone()
            
            if row:
                results.append({
                    "id": row[0],
                    "description": row[1],
                    "code_template": row[2],
                    "target_path": row[3],
                    "metadata": json.loads(row[4]),
                    "distance": float(distances[0][i])
                })
                
        return results
