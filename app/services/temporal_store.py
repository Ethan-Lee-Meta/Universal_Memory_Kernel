"""
Temporal Store - Time-based event management and temporal queries.
Implements timeline-based knowledge retrieval for UMK.
"""
import json
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime
import logging

logger = logging.getLogger("umk.temporal")


class TemporalStore:
    """
    Temporal event storage and queries.
    Supports time-range queries, event ordering, and conflict detection.
    """
    
    def __init__(self, db_connection):
        """Initialize with a database connection."""
        self.con = db_connection
    
    # --- Event Operations ---
    
    def create_event(self, event_id: str, project_id: str, workspace_id: str,
                     name: str, start_time: Optional[str] = None, 
                     end_time: Optional[str] = None,
                     props: Optional[Dict] = None, 
                     evidence: Optional[List[str]] = None,
                     created_at: str = "") -> bool:
        """Create a temporal event."""
        try:
            self.con.execute(
                "INSERT INTO temporal_event(event_id, project_id, workspace_id, name, "
                "start_time, end_time, props_json, evidence_json, created_at) VALUES(?,?,?,?,?,?,?,?,?);",
                (event_id, project_id, workspace_id, name, start_time, end_time,
                 json.dumps(props or {}), json.dumps(evidence or []), created_at)
            )
            return True
        except Exception as e:
            logger.error(f"Failed to create temporal event: {e}")
            return False
    
    def get_event(self, event_id: str) -> Optional[Dict[str, Any]]:
        """Get event by ID."""
        row = self.con.execute(
            "SELECT event_id, project_id, workspace_id, name, start_time, end_time, "
            "props_json, evidence_json, created_at FROM temporal_event WHERE event_id=?;",
            (event_id,)
        ).fetchone()
        if row:
            return {
                "event_id": row["event_id"],
                "project_id": row["project_id"],
                "workspace_id": row["workspace_id"],
                "name": row["name"],
                "start_time": row["start_time"],
                "end_time": row["end_time"],
                "props": json.loads(row["props_json"] or "{}"),
                "evidence": json.loads(row["evidence_json"] or "[]"),
                "created_at": row["created_at"],
            }
        return None
    
    def update_event(self, event_id: str, name: Optional[str] = None,
                     start_time: Optional[str] = None, end_time: Optional[str] = None,
                     props: Optional[Dict] = None) -> bool:
        """Update an existing event."""
        try:
            updates = []
            params = []
            if name is not None:
                updates.append("name=?")
                params.append(name)
            if start_time is not None:
                updates.append("start_time=?")
                params.append(start_time)
            if end_time is not None:
                updates.append("end_time=?")
                params.append(end_time)
            if props is not None:
                updates.append("props_json=?")
                params.append(json.dumps(props))
            
            if not updates:
                return True
            
            params.append(event_id)
            self.con.execute(
                f"UPDATE temporal_event SET {', '.join(updates)} WHERE event_id=?;",
                params
            )
            return True
        except Exception as e:
            logger.error(f"Failed to update temporal event: {e}")
            return False
    
    # --- Temporal Queries ---
    
    def query_time_range(self, project_id: str, workspace_id: str,
                         start: Optional[str] = None, end: Optional[str] = None,
                         limit: int = 100) -> List[Dict[str, Any]]:
        """
        Query events within a time range.
        Events are included if they overlap with the query range.
        """
        conditions = ["project_id=?", "workspace_id=?"]
        params: List[Any] = [project_id, workspace_id]
        
        if start:
            # Event ends after our start (or has no end)
            conditions.append("(end_time IS NULL OR end_time >= ?)")
            params.append(start)
        
        if end:
            # Event starts before our end (or has no start)
            conditions.append("(start_time IS NULL OR start_time <= ?)")
            params.append(end)
        
        params.append(limit)
        where = " AND ".join(conditions)
        
        rows = self.con.execute(
            f"SELECT event_id, name, start_time, end_time, props_json, evidence_json "
            f"FROM temporal_event WHERE {where} ORDER BY start_time LIMIT ?;",
            params
        ).fetchall()
        
        return [
            {
                "event_id": r["event_id"],
                "name": r["name"],
                "start_time": r["start_time"],
                "end_time": r["end_time"],
                "props": json.loads(r["props_json"] or "{}"),
                "evidence": json.loads(r["evidence_json"] or "[]"),
            }
            for r in rows
        ]
    
    def query_at_point(self, project_id: str, workspace_id: str,
                       timestamp: str) -> List[Dict[str, Any]]:
        """
        Query events active at a specific point in time.
        Returns events where start_time <= timestamp <= end_time.
        """
        rows = self.con.execute(
            "SELECT event_id, name, start_time, end_time, props_json, evidence_json "
            "FROM temporal_event WHERE project_id=? AND workspace_id=? "
            "AND (start_time IS NULL OR start_time <= ?) "
            "AND (end_time IS NULL OR end_time >= ?) "
            "ORDER BY start_time;",
            (project_id, workspace_id, timestamp, timestamp)
        ).fetchall()
        
        return [
            {
                "event_id": r["event_id"],
                "name": r["name"],
                "start_time": r["start_time"],
                "end_time": r["end_time"],
                "props": json.loads(r["props_json"] or "{}"),
                "evidence": json.loads(r["evidence_json"] or "[]"),
            }
            for r in rows
        ]
    
    def get_timeline(self, project_id: str, workspace_id: str,
                     limit: int = 100) -> List[Dict[str, Any]]:
        """
        Get a chronological timeline of all events.
        Events without start_time are placed at the end.
        """
        rows = self.con.execute(
            "SELECT event_id, name, start_time, end_time, props_json "
            "FROM temporal_event WHERE project_id=? AND workspace_id=? "
            "ORDER BY COALESCE(start_time, '9999-12-31') LIMIT ?;",
            (project_id, workspace_id, limit)
        ).fetchall()
        
        return [
            {
                "event_id": r["event_id"],
                "name": r["name"],
                "start_time": r["start_time"],
                "end_time": r["end_time"],
                "props": json.loads(r["props_json"] or "{}"),
            }
            for r in rows
        ]
    
    # --- Conflict Detection ---
    
    def find_overlapping(self, project_id: str, workspace_id: str,
                         start_time: str, end_time: str,
                         exclude_event_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Find events that overlap with the given time range.
        Useful for conflict detection.
        """
        params: List[Any] = [project_id, workspace_id, end_time, start_time]
        exclude_clause = ""
        if exclude_event_id:
            exclude_clause = " AND event_id != ?"
            params.append(exclude_event_id)
        
        rows = self.con.execute(
            f"SELECT event_id, name, start_time, end_time FROM temporal_event "
            f"WHERE project_id=? AND workspace_id=? "
            f"AND (start_time IS NULL OR start_time < ?) "
            f"AND (end_time IS NULL OR end_time > ?){exclude_clause};",
            params
        ).fetchall()
        
        return [
            {
                "event_id": r["event_id"],
                "name": r["name"],
                "start_time": r["start_time"],
                "end_time": r["end_time"],
            }
            for r in rows
        ]
    
    def check_temporal_consistency(self, project_id: str, workspace_id: str) -> Dict[str, Any]:
        """
        Check timeline for consistency issues.
        Returns list of potential problems.
        """
        issues = []
        
        # Check for events with end_time before start_time
        inverted = self.con.execute(
            "SELECT event_id, name, start_time, end_time FROM temporal_event "
            "WHERE project_id=? AND workspace_id=? "
            "AND start_time IS NOT NULL AND end_time IS NOT NULL "
            "AND end_time < start_time;",
            (project_id, workspace_id)
        ).fetchall()
        
        for r in inverted:
            issues.append({
                "type": "inverted_range",
                "event_id": r["event_id"],
                "name": r["name"],
                "message": f"Event ends before it starts: {r['start_time']} > {r['end_time']}"
            })
        
        # Check for very long duration events (potential data quality issue)
        # This is a soft check, not necessarily an error
        
        return {
            "consistent": len(issues) == 0,
            "issues": issues,
            "checked_at": datetime.utcnow().isoformat() + "Z"
        }
    
    def is_available(self) -> bool:
        """Check if temporal store is available (table exists)."""
        try:
            self.con.execute("SELECT 1 FROM temporal_event LIMIT 1;")
            return True
        except Exception:
            return False
