import sqlite3
import json
import numpy as np
from sentence_transformers import SentenceTransformer
from forge.extract import CompilationUnit

class PatternIndex:
    """
    Two-tier index:
    - SQLite for metadata + code (exact lookup)
    - SentenceTransformer embeddings for semantic search
    Uses all-MiniLM-L6-v2 (22MB, runs on CPU, fast)
    """
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.encoder = SentenceTransformer("all-MiniLM-L6-v2")
        self._init_db()
    
    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS patterns (
                id TEXT PRIMARY KEY,
                code TEXT NOT NULL,
                description TEXT,
                slots TEXT,  -- JSON
                dependencies TEXT,  -- JSON array
                test_code TEXT,
                ast_signature TEXT,
                embedding BLOB  -- numpy float32 array
            )
        """)
        conn.commit()
    
    def add(self, unit: CompilationUnit):
        embedding = self.encoder.encode(unit.description)
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            INSERT OR REPLACE INTO patterns 
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            unit.id, unit.code, unit.description,
            json.dumps(unit.slots), json.dumps(unit.dependencies),
            unit.test_code, unit.ast_signature,
            embedding.astype(np.float32).tobytes()
        ))
        conn.commit()
    
    def search(self, query: str, top_k: int = 20) -> list[CompilationUnit]:
        """Semantic search over pattern descriptions."""
        query_embedding = self.encoder.encode(query)
        conn = sqlite3.connect(self.db_path)
        rows = conn.execute("SELECT * FROM patterns").fetchall()
        
        scores = []
        for row in rows:
            pattern_embedding = np.frombuffer(row[7], dtype=np.float32)
            score = np.dot(query_embedding, pattern_embedding)
            scores.append((score, row))
        
        scores.sort(reverse=True)
        return [self._row_to_unit(row) for _, row in scores[:top_k]]
        
    def _row_to_unit(self, row):
        return CompilationUnit(
            id=row[0],
            code=row[1],
            description=row[2],
            slots=json.loads(row[3]),
            dependencies=json.loads(row[4]),
            test_code=row[5],
            ast_signature=row[6],
            language="python"
        )
    
    def count(self):
        conn = sqlite3.connect(self.db_path)
        return conn.execute("SELECT COUNT(*) FROM patterns").fetchone()[0]
