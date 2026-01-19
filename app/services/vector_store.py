"""
Vector Store Adapter - Abstract interface and implementations for vector search.
Supports pluggable backends: simple numpy-based, SQLite extension, or external.
"""
import json
import hashlib
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path
from typing import List, Tuple, Optional, Dict, Any
import logging

logger = logging.getLogger("umk.vector")


class VectorStoreAdapter(ABC):
    """Abstract interface for vector storage and retrieval."""
    
    @abstractmethod
    def upsert(self, embedding_id: str, vector: List[float], metadata: Dict[str, Any]) -> bool:
        """Insert or update a vector with metadata."""
        pass
    
    @abstractmethod
    def search(self, query_vector: List[float], top_k: int = 10, 
               filters: Optional[Dict[str, Any]] = None) -> List[Tuple[str, float, Dict[str, Any]]]:
        """Search for similar vectors. Returns list of (id, score, metadata)."""
        pass
    
    @abstractmethod
    def delete(self, embedding_id: str) -> bool:
        """Delete a vector by ID."""
        pass
    
    @abstractmethod
    def count(self) -> int:
        """Return total number of vectors."""
        pass
    
    @abstractmethod
    def is_available(self) -> bool:
        """Check if the vector store is available and functional."""
        pass


class SimpleVectorStore(VectorStoreAdapter):
    """
    Simple in-memory vector store using numpy for cosine similarity.
    Persists to JSON file for durability.
    """
    
    def __init__(self, storage_path: Path | None = None, *, dimension: int | None = None):
        self.dimension = int(dimension) if dimension is not None else 0
        if storage_path is None:
            self._persist = False
            self.storage_path = Path(tempfile.mkdtemp(prefix="umk_vec_"))
            self.index_file = None
        else:
            self._persist = True
            self.storage_path = storage_path
            self.storage_path.mkdir(parents=True, exist_ok=True)
            self.index_file = self.storage_path / "vectors.json"
        self.vectors: Dict[str, Dict[str, Any]] = {}
        self._load()
        self._numpy_available = self._check_numpy()
    
    def _check_numpy(self) -> bool:
        try:
            import numpy as np
            self.np = np
            return True
        except ImportError:
            logger.warning("NumPy not available, vector search will use pure Python (slower)")
            return False
    
    def _load(self):
        """Load vectors from disk."""
        if self._persist and self.index_file and self.index_file.exists():
            try:
                data = json.loads(self.index_file.read_text(encoding="utf-8"))
                self.vectors = data.get("vectors", {})
                logger.info(f"Loaded {len(self.vectors)} vectors from {self.index_file}")
            except Exception as e:
                logger.error(f"Failed to load vector index: {e}")
                self.vectors = {}
    
    def _save(self):
        """Persist vectors to disk."""
        if not self._persist or not self.index_file:
            return
        try:
            self.index_file.write_text(
                json.dumps({"vectors": self.vectors}, ensure_ascii=False),
                encoding="utf-8"
            )
        except Exception as e:
            logger.error(f"Failed to save vector index: {e}")
    
    def _cosine_similarity(self, v1: List[float], v2: List[float]) -> float:
        """Compute cosine similarity between two vectors."""
        if self._numpy_available:
            a = self.np.array(v1)
            b = self.np.array(v2)
            return float(self.np.dot(a, b) / (self.np.linalg.norm(a) * self.np.linalg.norm(b) + 1e-9))
        else:
            # Pure Python fallback
            dot = sum(a * b for a, b in zip(v1, v2))
            norm1 = sum(a * a for a in v1) ** 0.5
            norm2 = sum(b * b for b in v2) ** 0.5
            return dot / (norm1 * norm2 + 1e-9)
    
    def upsert(self, embedding_id: str, vector: List[float], metadata: Dict[str, Any]) -> bool:
        """Insert or update a vector with metadata."""
        if not self.dimension:
            self.dimension = len(vector)
        self.vectors[embedding_id] = {
            "vector": vector,
            "metadata": metadata
        }
        self._save()
        return True
    
    def search(self, query_vector: List[float], top_k: int = 10,
               filters: Optional[Dict[str, Any]] = None) -> List[Tuple[str, float, Dict[str, Any]]]:
        """Search for similar vectors using cosine similarity."""
        if not self.vectors:
            return []
        
        results = []
        for emb_id, data in self.vectors.items():
            # Apply filters
            if filters:
                meta = data.get("metadata", {})
                match = True
                for key, value in filters.items():
                    if meta.get(key) != value:
                        match = False
                        break
                if not match:
                    continue
            
            # Compute similarity
            score = self._cosine_similarity(query_vector, data["vector"])
            results.append((emb_id, score, data.get("metadata", {})))
        
        # Sort by score descending
        results.sort(key=lambda x: x[1], reverse=True)
        return results[:top_k]
    
    def delete(self, embedding_id: str) -> bool:
        """Delete a vector by ID."""
        if embedding_id in self.vectors:
            del self.vectors[embedding_id]
            self._save()
            return True
        return False
    
    def count(self) -> int:
        """Return total number of vectors."""
        return len(self.vectors)
    
    def is_available(self) -> bool:
        """Check if the vector store is available."""
        return True  # Simple store is always available


class EmbeddingService:
    """
    Service for generating embeddings from text.
    Supports multiple backends with graceful fallback.
    """
    
    def __init__(
        self,
        model_name: str = "all-MiniLM-L6-v2",
        *,
        use_model: bool = True,
        dimension: int | None = None,
    ):
        self.model_name = model_name
        self.model = None
        self.dim = 384  # Default dimension for MiniLM
        if dimension is not None:
            self.dim = int(dimension)
        import os
        if not use_model:
            self._available = True
            logger.info("Embeddings model disabled; using hash fallback")
        elif os.environ.get("UMK_MOCK_EMBEDDINGS"):
            self.model = None
            self._available = True
            logger.info("Mock embeddings enabled by environment variable")
        else:
            self._available = self._init_model()
    
    def _init_model(self) -> bool:
        """Try to initialize embedding model."""
        # Try sentence-transformers
        try:
            from sentence_transformers import SentenceTransformer
            self.model = SentenceTransformer(self.model_name)
            self.dim = self.model.get_sentence_embedding_dimension()
            logger.info(f"Loaded embedding model: {self.model_name} (dim={self.dim})")
            return True
        except ImportError:
            logger.warning("sentence-transformers not available")
        except Exception as e:
            logger.warning(f"Failed to load sentence-transformers model: {e}")
        
        # Fallback: try using a simple hash-based pseudo-embedding
        logger.info("Using hash-based pseudo-embeddings (install sentence-transformers for real embeddings)")
        return True  # Hash fallback is always available
    
    def embed(self, text: str) -> List[float]:
        """Generate embedding for text."""
        if self.model is not None:
            try:
                embedding = self.model.encode(text, convert_to_numpy=True)
                return embedding.tolist()
            except Exception as e:
                logger.error(f"Embedding failed: {e}")
        
        # Hash-based fallback (not semantic, but deterministic)
        return self._hash_embed(text)
    
    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for multiple texts."""
        if self.model is not None:
            try:
                embeddings = self.model.encode(texts, convert_to_numpy=True)
                return [e.tolist() for e in embeddings]
            except Exception as e:
                logger.error(f"Batch embedding failed: {e}")
        
        return [self._hash_embed(t) for t in texts]
    
    def _hash_embed(self, text: str) -> List[float]:
        """Generate pseudo-embedding using hash (deterministic but not semantic)."""
        # Use SHA256 to generate consistent pseudo-random values
        h = hashlib.sha256(text.encode("utf-8")).digest()
        # Expand to desired dimension using the hash as seed
        result = []
        for i in range(0, self.dim, 4):
            idx = i % 32
            if idx + 4 <= 32:
                val = int.from_bytes(h[idx:idx + 4], "big")
                result.append((val / 0xFFFFFFFF) * 2.0 - 1.0)
            else:
                result.append(0.0)
        return result[:self.dim]
    
    def is_available(self) -> bool:
        """Check if embedding service is available."""
        return self._available
    
    def get_dimension(self) -> int:
        """Return embedding dimension."""
        return self.dim


# Singleton instances for the application
_vector_store: Optional[VectorStoreAdapter] = None
_embedding_service: Optional[EmbeddingService] = None


def get_vector_store(umk_root: Path) -> VectorStoreAdapter:
    """Get or create the vector store singleton."""
    global _vector_store
    if _vector_store is None:
        _vector_store = SimpleVectorStore(umk_root / "index" / "vec")
    return _vector_store


def get_embedding_service() -> EmbeddingService:
    """Get or create the embedding service singleton."""
    global _embedding_service
    if _embedding_service is None:
        _embedding_service = EmbeddingService()
    return _embedding_service
