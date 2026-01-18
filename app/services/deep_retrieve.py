"""
Deep Retrieve Service - Multi-round retrieval with sufficiency checking.
Implements convergent deep search for comprehensive context gathering.
"""
import json
from typing import List, Dict, Any, Optional, Set, Tuple
import logging

logger = logging.getLogger("umk.deep_retrieve")


class DeepRetrieveService:
    """
    Deep retrieval with multi-round convergence.
    Expands search until sufficiency is met or max rounds reached.
    """
    
    def __init__(self, search_service, graph_store=None, temporal_store=None):
        """
        Initialize with dependencies.
        
        Args:
            search_service: The base search service for lex/vector/hybrid search
            graph_store: Optional graph store for entity expansion
            temporal_store: Optional temporal store for time-based filtering
        """
        self.search = search_service
        self.graph = graph_store
        self.temporal = temporal_store
    
    def deep_retrieve(self, project_id: str, workspace_id: str,
                      query: str, 
                      initial_results: List[Dict[str, Any]],
                      budget_tokens: int = 8000,
                      max_rounds: int = 3,
                      sufficiency_threshold: float = 0.8,
                      expansion_config: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Perform multi-round deep retrieval.
        
        Args:
            project_id: Project ID
            workspace_id: Workspace ID
            query: Original query
            initial_results: Results from initial search
            budget_tokens: Token budget
            max_rounds: Maximum retrieval rounds
            sufficiency_threshold: Stop when coverage >= threshold
            expansion_config: Optional config for expansion behavior
        
        Returns:
            {
                results: [...],
                rounds: int,
                coverage: float,
                expansion_log: [...],
                token_usage: int
            }
        """
        config = expansion_config or {}
        expand_graph = config.get("expand_graph", True) and self.graph is not None
        expand_temporal = config.get("expand_temporal", True) and self.temporal is not None
        expand_related = config.get("expand_related", True)
        
        all_results: Dict[str, Dict] = {}  # chunk_id -> result
        seen_chunk_ids: Set[str] = set()
        expansion_log: List[Dict] = []
        total_tokens = 0
        
        # Add initial results
        for r in initial_results:
            chunk_id = r.get("chunk_id", "")
            if chunk_id and chunk_id not in seen_chunk_ids:
                seen_chunk_ids.add(chunk_id)
                all_results[chunk_id] = r
                total_tokens += r.get("token_estimate", 100)
        
        expansion_log.append({
            "round": 0,
            "type": "initial",
            "added": len(initial_results),
            "total": len(all_results),
        })
        
        current_coverage = self._estimate_coverage(query, list(all_results.values()))
        
        for round_num in range(1, max_rounds + 1):
            if current_coverage >= sufficiency_threshold:
                logger.info(f"Deep retrieve converged at round {round_num-1} with coverage {current_coverage:.2f}")
                break
            
            if total_tokens >= budget_tokens:
                logger.info(f"Deep retrieve stopped at budget limit: {total_tokens}/{budget_tokens}")
                break
            
            round_added = 0
            
            # Strategy 1: Expand via graph relationships
            if expand_graph:
                graph_results = self._expand_via_graph(
                    project_id, workspace_id, 
                    list(all_results.values()),
                    seen_chunk_ids
                )
                for r in graph_results:
                    chunk_id = r.get("chunk_id", "")
                    if chunk_id and chunk_id not in seen_chunk_ids:
                        tokens = r.get("token_estimate", 100)
                        if total_tokens + tokens <= budget_tokens:
                            seen_chunk_ids.add(chunk_id)
                            all_results[chunk_id] = r
                            total_tokens += tokens
                            round_added += 1
                
                if graph_results:
                    expansion_log.append({
                        "round": round_num,
                        "type": "graph",
                        "added": len(graph_results),
                    })
            
            # Strategy 2: Expand via related chunks
            if expand_related:
                related_results = self._expand_related_chunks(
                    project_id, workspace_id,
                    list(all_results.values()),
                    seen_chunk_ids
                )
                for r in related_results:
                    chunk_id = r.get("chunk_id", "")
                    if chunk_id and chunk_id not in seen_chunk_ids:
                        tokens = r.get("token_estimate", 100)
                        if total_tokens + tokens <= budget_tokens:
                            seen_chunk_ids.add(chunk_id)
                            all_results[chunk_id] = r
                            total_tokens += tokens
                            round_added += 1
                
                if related_results:
                    expansion_log.append({
                        "round": round_num,
                        "type": "related",
                        "added": len(related_results),
                    })
            
            # Strategy 3: Temporal context
            if expand_temporal:
                temporal_results = self._expand_temporal(
                    project_id, workspace_id,
                    list(all_results.values()),
                    seen_chunk_ids
                )
                for r in temporal_results:
                    chunk_id = r.get("chunk_id", "")
                    if chunk_id and chunk_id not in seen_chunk_ids:
                        tokens = r.get("token_estimate", 100)
                        if total_tokens + tokens <= budget_tokens:
                            seen_chunk_ids.add(chunk_id)
                            all_results[chunk_id] = r
                            total_tokens += tokens
                            round_added += 1
                
                if temporal_results:
                    expansion_log.append({
                        "round": round_num,
                        "type": "temporal",
                        "added": len(temporal_results),
                    })
            
            if round_added == 0:
                logger.info(f"Deep retrieve: no new results in round {round_num}, stopping")
                break
            
            new_coverage = self._estimate_coverage(query, list(all_results.values()))
            logger.debug(f"Round {round_num}: added {round_added}, coverage {current_coverage:.2f} -> {new_coverage:.2f}")
            current_coverage = new_coverage
        
        # Sort results by relevance
        sorted_results = sorted(
            all_results.values(),
            key=lambda x: x.get("score", 0),
            reverse=True
        )
        
        return {
            "results": sorted_results,
            "rounds": round_num if 'round_num' in dir() else 0,
            "coverage": current_coverage,
            "expansion_log": expansion_log,
            "token_usage": total_tokens,
            "budget_tokens": budget_tokens,
            "sufficiency_met": current_coverage >= sufficiency_threshold,
        }
    
    def _estimate_coverage(self, query: str, results: List[Dict]) -> float:
        """
        Estimate query coverage based on results.
        Simple heuristic based on keyword overlap.
        """
        if not results:
            return 0.0
        
        # Extract query terms
        query_terms = set(query.lower().split())
        if not query_terms:
            return 1.0
        
        # Check coverage
        covered_terms: Set[str] = set()
        for r in results:
            content = r.get("content", "").lower()
            for term in query_terms:
                if term in content:
                    covered_terms.add(term)
        
        return len(covered_terms) / len(query_terms)
    
    def _expand_via_graph(self, project_id: str, workspace_id: str,
                          current_results: List[Dict],
                          seen_ids: Set[str]) -> List[Dict]:
        """
        Expand results by following graph relationships.
        """
        if not self.graph:
            return []
        
        expanded = []
        
        # Extract entity mentions from current results
        # This is a simplified implementation
        for result in current_results[:5]:  # Limit expansion source
            content = result.get("content", "")
            # In a real implementation, we would extract entities from content
            # For now, we skip this as it requires NER
        
        return expanded
    
    def _expand_related_chunks(self, project_id: str, workspace_id: str,
                               current_results: List[Dict],
                               seen_ids: Set[str]) -> List[Dict]:
        """
        Expand by finding related chunks from the same sources.
        """
        expanded = []
        
        # Get unique source IDs
        source_ids = set()
        for r in current_results:
            if r.get("source_id"):
                source_ids.add(r["source_id"])
        
        # For each source, get adjacent chunks
        # This would require database access, so we return empty for now
        # In a full implementation, we would query for chunks with nearby ordinals
        
        return expanded
    
    def _expand_temporal(self, project_id: str, workspace_id: str,
                         current_results: List[Dict],
                         seen_ids: Set[str]) -> List[Dict]:
        """
        Expand by finding temporally related content.
        """
        if not self.temporal:
            return []
        
        expanded = []
        # In a full implementation, we would:
        # 1. Extract time references from current results
        # 2. Query temporal_event for events in that timeframe
        # 3. Get chunks associated with those events
        
        return expanded


def check_sufficiency(query: str, results: List[Dict], min_results: int = 3,
                      min_coverage: float = 0.5) -> Tuple[bool, Dict[str, Any]]:
    """
    Check if search results are sufficient for the query.
    
    Returns:
        (is_sufficient, details)
    """
    if len(results) < min_results:
        return False, {
            "reason": "insufficient_count",
            "have": len(results),
            "need": min_results,
        }
    
    # Estimate coverage
    query_terms = set(query.lower().split())
    if not query_terms:
        return True, {"reason": "empty_query", "coverage": 1.0}
    
    covered = set()
    for r in results:
        content = r.get("content", "").lower()
        for term in query_terms:
            if term in content:
                covered.add(term)
    
    coverage = len(covered) / len(query_terms)
    
    if coverage < min_coverage:
        return False, {
            "reason": "low_coverage",
            "coverage": coverage,
            "threshold": min_coverage,
        }
    
    return True, {"reason": "sufficient", "coverage": coverage}
