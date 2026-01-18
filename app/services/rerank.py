"""
Rerank Service - Result reranking for improved relevance.
Supports multiple reranking strategies.
"""
import json
from typing import List, Dict, Any, Optional, Callable
import logging
import re

logger = logging.getLogger("umk.rerank")


class RerankService:
    """
    Rerank search results for improved relevance ordering.
    Supports multiple strategies: BM25-like scoring, cross-encoder, and simple heuristics.
    """
    
    def __init__(self, model_name: Optional[str] = None):
        """
        Initialize reranker.
        
        Args:
            model_name: Optional cross-encoder model name for neural reranking
        """
        self.model_name = model_name
        self.model = None
        self._neural_available = self._init_model() if model_name else False
    
    def _init_model(self) -> bool:
        """Try to initialize cross-encoder model."""
        try:
            from sentence_transformers import CrossEncoder
            self.model = CrossEncoder(self.model_name)
            logger.info(f"Loaded rerank model: {self.model_name}")
            return True
        except ImportError:
            logger.warning("sentence-transformers not available for reranking")
            return False
        except Exception as e:
            logger.warning(f"Failed to load rerank model: {e}")
            return False
    
    def rerank(self, query: str, results: List[Dict[str, Any]], 
               top_k: Optional[int] = None,
               strategy: str = "combined") -> List[Dict[str, Any]]:
        """
        Rerank results using specified strategy.
        
        Args:
            query: The original query
            results: List of search results to rerank
            top_k: Return only top k results (None = all)
            strategy: "neural", "bm25", "recency", "combined"
        
        Returns:
            Reranked results with updated scores
        """
        if not results:
            return results
        
        if strategy == "neural" and self._neural_available:
            scored = self._neural_rerank(query, results)
        elif strategy == "bm25":
            scored = self._bm25_rerank(query, results)
        elif strategy == "recency":
            scored = self._recency_rerank(results)
        else:  # combined
            scored = self._combined_rerank(query, results)
        
        # Sort by new score
        scored.sort(key=lambda x: x.get("rerank_score", 0), reverse=True)
        
        if top_k:
            scored = scored[:top_k]
        
        return scored
    
    def _neural_rerank(self, query: str, results: List[Dict]) -> List[Dict]:
        """Rerank using cross-encoder model."""
        if not self.model:
            return self._bm25_rerank(query, results)
        
        try:
            pairs = [(query, r.get("content", "")) for r in results]
            scores = self.model.predict(pairs)
            
            for i, r in enumerate(results):
                r["rerank_score"] = float(scores[i])
                r["rerank_method"] = "neural"
            
            return results
        except Exception as e:
            logger.error(f"Neural rerank failed: {e}")
            return self._bm25_rerank(query, results)
    
    def _bm25_rerank(self, query: str, results: List[Dict]) -> List[Dict]:
        """Rerank using BM25-like scoring."""
        query_terms = self._tokenize(query)
        
        # Calculate IDF approximation
        doc_freq: Dict[str, int] = {}
        for term in query_terms:
            for r in results:
                content = r.get("content", "").lower()
                if term in content:
                    doc_freq[term] = doc_freq.get(term, 0) + 1
        
        n_docs = len(results) + 1  # Avoid division by zero
        
        for r in results:
            content = r.get("content", "").lower()
            content_terms = self._tokenize(content)
            doc_len = len(content_terms)
            avg_len = 500  # Approximate average
            
            score = 0.0
            k1 = 1.5
            b = 0.75
            
            for term in query_terms:
                if term in content:
                    tf = content.count(term)
                    df = doc_freq.get(term, 1)
                    idf = max(0.1, (n_docs - df + 0.5) / (df + 0.5))
                    
                    numerator = tf * (k1 + 1)
                    denominator = tf + k1 * (1 - b + b * (doc_len / avg_len))
                    score += idf * (numerator / denominator)
            
            # Blend with original score
            original_score = r.get("score", 0)
            r["rerank_score"] = 0.6 * score + 0.4 * original_score
            r["rerank_method"] = "bm25"
        
        return results
    
    def _recency_rerank(self, results: List[Dict]) -> List[Dict]:
        """Rerank with preference for recent content."""
        for r in results:
            original_score = r.get("score", 0)
            
            # Parse timestamp if available
            created_at = r.get("created_at", "")
            recency_boost = 0.0
            
            if created_at:
                try:
                    from datetime import datetime
                    dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                    now = datetime.now(dt.tzinfo)
                    days_old = (now - dt).days
                    # Decay factor: recent content gets boost
                    recency_boost = max(0, 1.0 - (days_old / 365))
                except:
                    pass
            
            r["rerank_score"] = original_score * (1 + 0.2 * recency_boost)
            r["rerank_method"] = "recency"
        
        return results
    
    def _combined_rerank(self, query: str, results: List[Dict]) -> List[Dict]:
        """Combine multiple reranking signals."""
        # Start with BM25
        results = self._bm25_rerank(query, results)
        
        # Add recency signal
        for r in results:
            created_at = r.get("created_at", "")
            recency_boost = 0.0
            
            if created_at:
                try:
                    from datetime import datetime
                    dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                    now = datetime.now(dt.tzinfo)
                    days_old = (now - dt).days
                    recency_boost = max(0, 0.3 - (days_old / 1000))
                except:
                    pass
            
            # Add position signal (earlier results might be more relevant)
            position_boost = 0.0
            if "ordinal" in r:
                # Prefer content from beginning/end of document
                ordinal = r.get("ordinal", 0)
                if ordinal <= 3:
                    position_boost = 0.1 * (4 - ordinal)
            
            r["rerank_score"] = r.get("rerank_score", 0) + recency_boost + position_boost
            r["rerank_method"] = "combined"
        
        return results
    
    def _tokenize(self, text: str) -> List[str]:
        """Simple tokenization."""
        # Remove punctuation and split
        text = re.sub(r'[^\w\s]', ' ', text.lower())
        return [t for t in text.split() if len(t) > 2]
    
    def is_available(self) -> bool:
        """Check if rerank service is available."""
        return True  # Fallback strategies always work


def create_reranker(model_name: Optional[str] = None) -> RerankService:
    """Factory function to create reranker."""
    return RerankService(model_name)
