"""
Graph Store - Entity, Edge, and Alias management with multi-hop traversal.
Implements graph-based knowledge retrieval for UMK.
"""
import json
from typing import List, Dict, Any, Optional, Set, Tuple
from pathlib import Path
import logging

logger = logging.getLogger("umk.graph")


class GraphStore:
    """
    Graph storage and traversal for entity-relationship knowledge.
    Uses SQLite as backend storage.
    """
    
    def __init__(self, db_connection):
        """Initialize with a database connection."""
        self.con = db_connection
    
    # --- Entity Operations ---
    
    def create_entity(self, entity_id: str, project_id: str, workspace_id: str,
                      entity_type: str, canonical_name: str, 
                      props: Optional[Dict] = None, created_at: str = "") -> bool:
        """Create a new entity."""
        try:
            self.con.execute(
                "INSERT INTO entity(entity_id, project_id, workspace_id, type, canonical_name, props_json, created_at, updated_at) "
                "VALUES(?,?,?,?,?,?,?,?);",
                (entity_id, project_id, workspace_id, entity_type, canonical_name, 
                 json.dumps(props or {}), created_at, created_at)
            )
            return True
        except Exception as e:
            logger.error(f"Failed to create entity: {e}")
            return False
    
    def get_entity(self, entity_id: str) -> Optional[Dict[str, Any]]:
        """Get entity by ID."""
        row = self.con.execute(
            "SELECT entity_id, project_id, workspace_id, type, canonical_name, props_json, created_at, updated_at "
            "FROM entity WHERE entity_id=?;",
            (entity_id,)
        ).fetchone()
        if row:
            return {
                "entity_id": row["entity_id"],
                "project_id": row["project_id"],
                "workspace_id": row["workspace_id"],
                "type": row["type"],
                "canonical_name": row["canonical_name"],
                "props": json.loads(row["props_json"] or "{}"),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
        return None
    
    def find_entity_by_name(self, project_id: str, workspace_id: str, 
                            name: str, entity_type: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Find entity by canonical name or alias."""
        # First try canonical name
        if entity_type:
            row = self.con.execute(
                "SELECT entity_id FROM entity WHERE project_id=? AND workspace_id=? AND canonical_name=? AND type=?;",
                (project_id, workspace_id, name, entity_type)
            ).fetchone()
        else:
            row = self.con.execute(
                "SELECT entity_id FROM entity WHERE project_id=? AND workspace_id=? AND canonical_name=?;",
                (project_id, workspace_id, name)
            ).fetchone()
        
        if row:
            return self.get_entity(row["entity_id"])
        
        # Try aliases
        alias_row = self.con.execute(
            "SELECT e.entity_id FROM entity e JOIN entity_alias a ON e.entity_id=a.entity_id "
            "WHERE e.project_id=? AND e.workspace_id=? AND a.alias=?;",
            (project_id, workspace_id, name)
        ).fetchone()
        
        if alias_row:
            return self.get_entity(alias_row["entity_id"])
        
        return None
    
    def list_entities(self, project_id: str, workspace_id: str,
                      entity_type: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        """List entities with optional type filter."""
        if entity_type:
            rows = self.con.execute(
                "SELECT entity_id, type, canonical_name, props_json FROM entity "
                "WHERE project_id=? AND workspace_id=? AND type=? LIMIT ?;",
                (project_id, workspace_id, entity_type, limit)
            ).fetchall()
        else:
            rows = self.con.execute(
                "SELECT entity_id, type, canonical_name, props_json FROM entity "
                "WHERE project_id=? AND workspace_id=? LIMIT ?;",
                (project_id, workspace_id, limit)
            ).fetchall()
        
        return [
            {
                "entity_id": r["entity_id"],
                "type": r["type"],
                "canonical_name": r["canonical_name"],
                "props": json.loads(r["props_json"] or "{}"),
            }
            for r in rows
        ]
    
    # --- Alias Operations ---
    
    def add_alias(self, entity_id: str, alias: str) -> bool:
        """Add an alias for an entity."""
        try:
            self.con.execute(
                "INSERT OR IGNORE INTO entity_alias(entity_id, alias) VALUES(?,?);",
                (entity_id, alias)
            )
            return True
        except Exception as e:
            logger.error(f"Failed to add alias: {e}")
            return False
    
    def get_aliases(self, entity_id: str) -> List[str]:
        """Get all aliases for an entity."""
        rows = self.con.execute(
            "SELECT alias FROM entity_alias WHERE entity_id=?;",
            (entity_id,)
        ).fetchall()
        return [r["alias"] for r in rows]
    
    # --- Edge Operations ---
    
    def create_edge(self, edge_id: str, project_id: str, workspace_id: str,
                    src_entity_id: str, dst_entity_id: str, predicate: str,
                    props: Optional[Dict] = None, weight: float = 1.0,
                    created_at: str = "", created_run_id: Optional[str] = None) -> bool:
        """Create an edge (relationship) between entities."""
        try:
            self.con.execute(
                "INSERT INTO edge(edge_id, project_id, workspace_id, src_entity_id, dst_entity_id, "
                "predicate, props_json, weight, created_at, created_run_id) VALUES(?,?,?,?,?,?,?,?,?,?);",
                (edge_id, project_id, workspace_id, src_entity_id, dst_entity_id, 
                 predicate, json.dumps(props or {}), weight, created_at, created_run_id)
            )
            return True
        except Exception as e:
            logger.error(f"Failed to create edge: {e}")
            return False
    
    def get_edges_from(self, entity_id: str, predicate: Optional[str] = None) -> List[Dict[str, Any]]:
        """Get all outgoing edges from an entity."""
        if predicate:
            rows = self.con.execute(
                "SELECT edge_id, dst_entity_id, predicate, props_json, weight FROM edge "
                "WHERE src_entity_id=? AND predicate=?;",
                (entity_id, predicate)
            ).fetchall()
        else:
            rows = self.con.execute(
                "SELECT edge_id, dst_entity_id, predicate, props_json, weight FROM edge "
                "WHERE src_entity_id=?;",
                (entity_id,)
            ).fetchall()
        
        return [
            {
                "edge_id": r["edge_id"],
                "target_id": r["dst_entity_id"],
                "predicate": r["predicate"],
                "props": json.loads(r["props_json"] or "{}"),
                "weight": r["weight"],
            }
            for r in rows
        ]
    
    def get_edges_to(self, entity_id: str, predicate: Optional[str] = None) -> List[Dict[str, Any]]:
        """Get all incoming edges to an entity."""
        if predicate:
            rows = self.con.execute(
                "SELECT edge_id, src_entity_id, predicate, props_json, weight FROM edge "
                "WHERE dst_entity_id=? AND predicate=?;",
                (entity_id, predicate)
            ).fetchall()
        else:
            rows = self.con.execute(
                "SELECT edge_id, src_entity_id, predicate, props_json, weight FROM edge "
                "WHERE dst_entity_id=?;",
                (entity_id,)
            ).fetchall()
        
        return [
            {
                "edge_id": r["edge_id"],
                "source_id": r["src_entity_id"],
                "predicate": r["predicate"],
                "props": json.loads(r["props_json"] or "{}"),
                "weight": r["weight"],
            }
            for r in rows
        ]
    
    # --- Graph Traversal ---
    
    def expand_multi_hop(self, start_entity_ids: List[str], max_hops: int = 2,
                         predicates: Optional[List[str]] = None,
                         directions: str = "both") -> Dict[str, Any]:
        """
        Expand graph from starting entities up to max_hops.
        Returns entities and edges discovered.
        
        Args:
            start_entity_ids: Starting entity IDs
            max_hops: Maximum traversal depth
            predicates: Optional filter on edge predicates
            directions: 'out', 'in', or 'both'
        
        Returns:
            {entities: [...], edges: [...], paths: [...]}
        """
        visited_entities: Set[str] = set()
        visited_edges: Set[str] = set()
        all_entities: List[Dict] = []
        all_edges: List[Dict] = []
        
        current_layer = set(start_entity_ids)
        
        for hop in range(max_hops):
            next_layer: Set[str] = set()
            
            for entity_id in current_layer:
                if entity_id in visited_entities:
                    continue
                visited_entities.add(entity_id)
                
                # Get entity info
                entity = self.get_entity(entity_id)
                if entity:
                    all_entities.append(entity)
                
                # Get outgoing edges
                if directions in ("out", "both"):
                    for edge in self.get_edges_from(entity_id):
                        if predicates and edge["predicate"] not in predicates:
                            continue
                        if edge["edge_id"] not in visited_edges:
                            visited_edges.add(edge["edge_id"])
                            all_edges.append({
                                "edge_id": edge["edge_id"],
                                "source_id": entity_id,
                                "target_id": edge["target_id"],
                                "predicate": edge["predicate"],
                                "weight": edge["weight"],
                            })
                            next_layer.add(edge["target_id"])
                
                # Get incoming edges
                if directions in ("in", "both"):
                    for edge in self.get_edges_to(entity_id):
                        if predicates and edge["predicate"] not in predicates:
                            continue
                        if edge["edge_id"] not in visited_edges:
                            visited_edges.add(edge["edge_id"])
                            all_edges.append({
                                "edge_id": edge["edge_id"],
                                "source_id": edge["source_id"],
                                "target_id": entity_id,
                                "predicate": edge["predicate"],
                                "weight": edge["weight"],
                            })
                            next_layer.add(edge["source_id"])
            
            current_layer = next_layer - visited_entities
            if not current_layer:
                break
        
        return {
            "entities": all_entities,
            "edges": all_edges,
            "entity_count": len(all_entities),
            "edge_count": len(all_edges),
            "hops_used": min(hop + 1, max_hops) if all_entities else 0,
        }
    
    def find_paths(self, source_id: str, target_id: str, max_length: int = 3) -> List[List[Dict]]:
        """
        Find paths between two entities (BFS).
        Returns list of paths, each path is a list of edges.
        """
        if source_id == target_id:
            return [[]]
        
        paths: List[List[Dict]] = []
        queue: List[Tuple[str, List[Dict]]] = [(source_id, [])]
        visited = {source_id}
        
        while queue and len(paths) < 10:  # Limit results
            current, path = queue.pop(0)
            
            if len(path) >= max_length:
                continue
            
            for edge in self.get_edges_from(current):
                new_path = path + [{
                    "edge_id": edge["edge_id"],
                    "source_id": current,
                    "target_id": edge["target_id"],
                    "predicate": edge["predicate"],
                }]
                
                if edge["target_id"] == target_id:
                    paths.append(new_path)
                elif edge["target_id"] not in visited:
                    visited.add(edge["target_id"])
                    queue.append((edge["target_id"], new_path))
        
        return paths
    
    def is_available(self) -> bool:
        """Check if graph store is available (tables exist)."""
        try:
            self.con.execute("SELECT 1 FROM entity LIMIT 1;")
            self.con.execute("SELECT 1 FROM edge LIMIT 1;")
            return True
        except Exception:
            return False
