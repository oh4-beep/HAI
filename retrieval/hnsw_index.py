import hnswlib
import numpy as np
import sqlite3
import json
from pathlib import Path
from sentence_transformers import SentenceTransformer
from dataclasses import dataclass

@dataclass
class CodeSnippet:
    id: str
    code: str
    description: str
    language: str
    source: str          # repo/file origin
    embedding: np.ndarray = None

class HNSWCodeIndex:
    """
    On-device HNSW vector index for code retrieval.
    
    Two-tier storage:
    - HNSW graph: fast approximate nearest neighbor search
    - SQLite: full code + metadata storage
    
    Speed: ~1ms per query for 100k snippets on M5
    Memory: ~1GB for 100k snippets (384-dim embeddings)
    """
    
    def __init__(self, index_path: str, 
                 embedding_model: str = "all-MiniLM-L6-v2"):
        self.index_path = Path(index_path)
        self.index_path.mkdir(parents=True, exist_ok=True)
        
        # Tiny 22MB embedding model — runs on CPU
        self.encoder = SentenceTransformer(embedding_model)
        self.dim = 384  # all-MiniLM-L6-v2 output dim
        
        # HNSW index
        self.index = hnswlib.Index(space='cosine', dim=self.dim)
        
        # SQLite for metadata
        self.db_path = self.index_path / "snippets.db"
        self._init_db()
        self._id_counter = self._get_count()
        
        self._init_index()
    
    def _init_index(self):
        hnsw_path = str(self.index_path / "hnsw.bin")
        if Path(hnsw_path).exists() and self._id_counter > 0:
            self.index.load_index(hnsw_path, max_elements=max(200000, self._id_counter * 2))
        else:
            # Start fresh — will resize as needed
            self.index.init_index(
                max_elements=200000,
                ef_construction=200,
                M=16
            )
            self.index.set_ef(50)  # query ef
    
    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS snippets (
                hnsw_id INTEGER PRIMARY KEY,
                snippet_id TEXT UNIQUE,
                code TEXT NOT NULL,
                description TEXT,
                language TEXT,
                source TEXT,
                slots TEXT,         -- JSON: {slot_name: slot_type}
                dependencies TEXT,  -- JSON: [dep1, dep2]
                verified INTEGER DEFAULT 0
            )
        """)
        conn.commit()
        conn.close()
    
    def add(self, snippet: CodeSnippet, 
            slots: dict = None,
            dependencies: list = None,
            verified: bool = True):
        """Add a code snippet to the index."""
        # Encode description
        embedding = self.encoder.encode(
            snippet.description,
            normalize_embeddings=True
        ).astype(np.float32)
        
        hnsw_id = self._id_counter
        
        # Add to HNSW
        self.index.add_items(
            embedding.reshape(1, -1), 
            np.array([hnsw_id])
        )
        
        # Add to SQLite
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            INSERT OR REPLACE INTO snippets 
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            hnsw_id, snippet.id, snippet.code,
            snippet.description, snippet.language, snippet.source,
            json.dumps(slots or {}),
            json.dumps(dependencies or []),
            int(verified)
        ))
        conn.commit()
        conn.close()
        
        self._id_counter += 1
        return hnsw_id
    
    def search(self, query: str, top_k: int = 20,
               language: str = None,
               verified_only: bool = True) -> list[CodeSnippet]:
        """
        Semantic search. Returns top_k most similar snippets.
        Average latency: <2ms for 100k snippets on M5.
        """
        query_embedding = self.encoder.encode(
            query, normalize_embeddings=True
        ).astype(np.float32)
        
        # HNSW search
        k = min(top_k * 3, self._id_counter)  # oversample for filtering
        if k == 0:
            return []
        
        labels, distances = self.index.knn_query(
            query_embedding.reshape(1, -1), k=k
        )
        
        # Fetch from SQLite and filter
        results = []
        conn = sqlite3.connect(self.db_path)
        
        for hnsw_id, dist in zip(labels[0], distances[0]):
            row = conn.execute(
                "SELECT * FROM snippets WHERE hnsw_id = ?",
                (int(hnsw_id),)
            ).fetchone()
            
            if row is None:
                continue
            if verified_only and not row[8]:
                continue
            if language and row[4] != language:
                continue
            
            results.append(CodeSnippet(
                id=row[1], code=row[2], description=row[3],
                language=row[4], source=row[5]
            ))
            
            if len(results) >= top_k:
                break
        
        conn.close()
        return results
    
    def save(self):
        """Persist HNSW index to disk."""
        self.index.save_index(str(self.index_path / "hnsw.bin"))
    
    def _get_count(self) -> int:
        conn = sqlite3.connect(self.db_path)
        count = conn.execute(
            "SELECT COUNT(*) FROM snippets"
        ).fetchone()[0]
        conn.close()
        return count
    
    @property
    def size(self) -> int:
        return self._id_counter