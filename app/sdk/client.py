"""
UMK Python SDK - Typed client for UMK REST API.
Provides a clean, type-safe interface for memory operations.

Usage:
    from umk.sdk import UMKClient
    
    client = UMKClient("http://127.0.0.1:7000")
    
    # Create project
    project = client.create_project("My Project")
    
    # Search memory
    results = client.search(project.project_id, workspace_id, "query")
"""
import json
import urllib.request
import urllib.error
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Union
from datetime import datetime
import logging

logger = logging.getLogger("umk.sdk")


# ===============================
# Data Transfer Objects (DTOs)
# ===============================

@dataclass
class Project:
    project_id: str
    name: str
    description: str = ""
    created_at: str = ""
    updated_at: str = ""

@dataclass
class Workspace:
    workspace_id: str
    project_id: str
    name: str
    kind: str = "generic"
    created_at: str = ""
    updated_at: str = ""

@dataclass
class Source:
    source_id: str
    project_id: str
    workspace_id: str
    uri: str
    type: str
    status: str
    created_at: str = ""

@dataclass
class Chunk:
    chunk_id: str
    source_id: str
    project_id: str
    workspace_id: str
    ordinal: int
    content: str
    span_start: int = 0
    span_end: int = 0
    token_estimate: int = 0
    hash: str = ""

@dataclass
class SearchResult:
    chunk_id: str
    content: str
    score: float
    source_id: str = ""
    ordinal: int = 0
    token_estimate: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)

@dataclass
class ContextPack:
    contextpack_id: str
    digest: str
    sections: Dict[str, Any] = field(default_factory=dict)
    report: Dict[str, Any] = field(default_factory=dict)
    token_usage: int = 0

@dataclass 
class Decision:
    decision_id: str
    run_id: str
    kind: str
    candidate: Dict[str, Any] = field(default_factory=dict)
    reason: str = ""
    evidence_refs: List[Dict] = field(default_factory=list)

@dataclass
class Run:
    run_id: str
    project_id: str
    workspace_id: str
    kind: str
    status: str
    started_at: str = ""
    finished_at: str = ""

@dataclass
class ChangeSet:
    changeset_id: str
    project_id: str
    workspace_id: str
    status: str
    summary: str = ""

@dataclass
class UMKError(Exception):
    """UMK API Error."""
    code: str
    message: str
    details: Dict[str, Any] = field(default_factory=dict)
    retryable: bool = False
    
    def __str__(self):
        return f"{self.code}: {self.message}"


# ===============================
# Client Implementation
# ===============================

class UMKClient:
    """
    UMK REST API Client with typed methods.
    """
    
    def __init__(self, base_url: str = "http://127.0.0.1:7000",
                 timeout: int = 30,
                 retry_count: int = 3,
                 retry_delay: float = 1.0):
        """
        Initialize UMK client.
        
        Args:
            base_url: UMK API base URL
            timeout: Request timeout in seconds
            retry_count: Number of retries for failed requests
            retry_delay: Delay between retries in seconds
        """
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retry_count = retry_count
        self.retry_delay = retry_delay
        self._request_id_counter = 0
    
    def _make_request_id(self) -> str:
        """Generate unique request ID."""
        self._request_id_counter += 1
        ts = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
        return f"sdk-{ts}-{self._request_id_counter}"
    
    def _request(self, method: str, path: str, body: Optional[Dict] = None) -> Dict:
        """Make HTTP request with retry logic."""
        url = self.base_url + path
        headers = {
            "Content-Type": "application/json",
            "X-Request-Id": self._make_request_id(),
        }
        
        data = None
        if body is not None:
            data = json.dumps(body).encode('utf-8')
        
        last_error = None
        
        for attempt in range(self.retry_count):
            try:
                req = urllib.request.Request(url, data=data, headers=headers, method=method)
                
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    response_data = json.loads(resp.read().decode('utf-8'))
                    
                    # Check for error in response
                    if "error" in response_data and response_data["error"]:
                        err = response_data["error"]
                        raise UMKError(
                            code=err.get("code", "UNKNOWN"),
                            message=err.get("message", "Unknown error"),
                            details=err.get("details", {}),
                            retryable=err.get("retryable", False)
                        )
                    
                    return response_data.get("data", response_data)
                    
            except urllib.error.HTTPError as e:
                error_body = e.read().decode('utf-8')
                try:
                    error_data = json.loads(error_body)
                    err = error_data.get("error", {})
                    last_error = UMKError(
                        code=err.get("code", f"HTTP_{e.code}"),
                        message=err.get("message", e.reason),
                        details=err.get("details", {}),
                        retryable=err.get("retryable", e.code >= 500)
                    )
                except:
                    last_error = UMKError(
                        code=f"HTTP_{e.code}",
                        message=e.reason,
                        retryable=e.code >= 500
                    )
                
                if not last_error.retryable or attempt == self.retry_count - 1:
                    raise last_error
                    
            except urllib.error.URLError as e:
                last_error = UMKError(
                    code="NETWORK_ERROR",
                    message=str(e.reason),
                    retryable=True
                )
                
                if attempt == self.retry_count - 1:
                    raise last_error
            
            # Wait before retry
            import time
            time.sleep(self.retry_delay * (attempt + 1))
        
        raise last_error or UMKError(code="UNKNOWN", message="Request failed")
    
    # ===============================
    # Health & Capabilities
    # ===============================
    
    def health(self, deep: bool = False) -> Dict[str, Any]:
        """Check API health."""
        path = "/v1/health"
        if deep:
            path += "?deep=true"
        return self._request("GET", path)
    
    def capabilities(self) -> Dict[str, bool]:
        """Get API capabilities."""
        result = self._request("GET", "/v1/capabilities")
        return result.get("features", {})
    
    # ===============================
    # Projects & Workspaces
    # ===============================
    
    def create_project(self, name: str, description: str = "") -> Project:
        """Create a new project."""
        result = self._request("POST", "/v1/projects", {
            "name": name,
            "description": description
        })
        return Project(
            project_id=result.get("project_id", ""),
            name=name,
            description=description,
            created_at=result.get("created_at", "")
        )
    
    def create_workspace(self, project_id: str, name: str, 
                         kind: str = "generic") -> Workspace:
        """Create a new workspace."""
        result = self._request("POST", f"/v1/projects/{project_id}/workspaces", {
            "name": name,
            "kind": kind
        })
        return Workspace(
            workspace_id=result.get("workspace_id", ""),
            project_id=project_id,
            name=name,
            kind=kind,
            created_at=result.get("created_at", "")
        )
    
    # ===============================
    # Sources & Ingestion
    # ===============================
    
    def register_source(self, project_id: str, workspace_id: str,
                        uri: str, source_type: str = "text") -> Source:
        """Register a new source."""
        result = self._request("POST", "/v1/sources", {
            "project_id": project_id,
            "workspace_id": workspace_id,
            "uri": uri,
            "type": source_type
        })
        return Source(
            source_id=result.get("source_id", ""),
            project_id=project_id,
            workspace_id=workspace_id,
            uri=uri,
            type=source_type,
            status=result.get("status", "")
        )
    
    def ingest_source(self, source_id: str, raw_content: str = "") -> Dict[str, Any]:
        """Ingest source content."""
        body = {}
        if raw_content:
            body["raw_content"] = raw_content
        return self._request("POST", f"/v1/sources/{source_id}/ingest", body)
    
    def get_chunks(self, project_id: str, workspace_id: str,
                   source_id: Optional[str] = None, limit: int = 50) -> List[Chunk]:
        """Get evidence chunks."""
        path = f"/v1/chunks?project_id={project_id}&workspace_id={workspace_id}&limit={limit}"
        if source_id:
            path += f"&source_id={source_id}"
        
        result = self._request("GET", path)
        return [
            Chunk(
                chunk_id=c.get("chunk_id", ""),
                source_id=c.get("source_id", ""),
                project_id=c.get("project_id", ""),
                workspace_id=c.get("workspace_id", ""),
                ordinal=c.get("ordinal", 0),
                content=c.get("content", ""),
                span_start=c.get("span_start", 0),
                span_end=c.get("span_end", 0),
                token_estimate=c.get("token_estimate", 0),
                hash=c.get("hash", "")
            )
            for c in result.get("chunks", [])
        ]
    
    # ===============================
    # Search & Retrieval
    # ===============================
    
    def search(self, project_id: str, workspace_id: str, query: str,
               mode: str = "lex", limit: int = 10, 
               filters: Optional[Dict] = None) -> List[SearchResult]:
        """Search memory."""
        body = {
            "project_id": project_id,
            "workspace_id": workspace_id,
            "query": query,
            "mode": mode,
            "limit": limit
        }
        if filters:
            body["filters"] = filters
        
        result = self._request("POST", "/v1/search", body)
        return [
            SearchResult(
                chunk_id=r.get("chunk_id", ""),
                content=r.get("content", ""),
                score=r.get("score", 0.0),
                source_id=r.get("source_id", ""),
                ordinal=r.get("ordinal", 0),
                token_estimate=r.get("token_estimate", 0),
                metadata=r.get("metadata", {})
            )
            for r in result.get("results", [])
        ]
    
    def build_context(self, project_id: str, workspace_id: str, query: str,
                      task_type: str = "", budget_tokens: int = 8000) -> ContextPack:
        """Build a context pack."""
        result = self._request("POST", "/v1/contextpacks", {
            "project_id": project_id,
            "workspace_id": workspace_id,
            "query": query,
            "task_type": task_type,
            "budget_tokens": budget_tokens
        })
        return ContextPack(
            contextpack_id=result.get("contextpack_id", ""),
            digest=result.get("digest", ""),
            sections=result.get("sections", {}),
            report=result.get("report", {}),
            token_usage=result.get("token_usage", 0)
        )
    
    # ===============================
    # Governance & Memory
    # ===============================
    
    def memorize(self, project_id: str, workspace_id: str,
                 messages: List[Dict], source_ids: Optional[List[str]] = None,
                 dry_run: bool = True) -> Dict[str, Any]:
        """Memorize information."""
        return self._request("POST", "/v1/memorize", {
            "project_id": project_id,
            "workspace_id": workspace_id,
            "inputs": {
                "messages": messages,
                "source_ids": source_ids or []
            },
            "dry_run": dry_run
        })
    
    def get_run(self, run_id: str) -> Run:
        """Get run details."""
        result = self._request("GET", f"/v1/runs/{run_id}")
        return Run(
            run_id=result.get("run_id", ""),
            project_id=result.get("project_id", ""),
            workspace_id=result.get("workspace_id", ""),
            kind=result.get("kind", ""),
            status=result.get("status", ""),
            started_at=result.get("started_at", ""),
            finished_at=result.get("finished_at", "")
        )
    
    def get_run_decisions(self, run_id: str) -> List[Decision]:
        """Get decisions for a run."""
        result = self._request("GET", f"/v1/runs/{run_id}/decisions")
        return [
            Decision(
                decision_id=d.get("decision_id", ""),
                run_id=d.get("run_id", ""),
                kind=d.get("kind", ""),
                candidate=d.get("candidate", {}),
                reason=d.get("reason", ""),
                evidence_refs=d.get("evidence_refs", [])
            )
            for d in result.get("decisions", [])
        ]
    
    # ===============================
    # ChangeSets
    # ===============================
    
    def create_changeset(self, project_id: str, workspace_id: str,
                         summary: str, diff: Dict) -> ChangeSet:
        """Create a changeset."""
        result = self._request("POST", "/v1/changesets", {
            "project_id": project_id,
            "workspace_id": workspace_id,
            "summary": summary,
            "diff": diff
        })
        return ChangeSet(
            changeset_id=result.get("changeset_id", ""),
            project_id=project_id,
            workspace_id=workspace_id,
            status=result.get("status", "draft"),
            summary=summary
        )
    
    def apply_changeset(self, changeset_id: str) -> Dict[str, Any]:
        """Apply a changeset."""
        return self._request("POST", f"/v1/changesets/{changeset_id}/apply", {})
    
    def undo_last(self, project_id: str, workspace_id: str) -> Dict[str, Any]:
        """Undo last changeset."""
        return self._request("POST", f"/v1/projects/{project_id}/workspaces/{workspace_id}/undo_last", {})
    
    # ===============================
    # Capsules
    # ===============================
    
    def export_capsule(self, project_id: str, workspace_id: str) -> Dict[str, Any]:
        """Export workspace to capsule."""
        return self._request("POST", "/v1/capsules/export", {
            "project_id": project_id,
            "workspace_id": workspace_id
        })
    
    def import_capsule(self, capsule_path: str, 
                       conflict_policy: str = "reject") -> Dict[str, Any]:
        """Import capsule."""
        return self._request("POST", "/v1/capsules/import", {
            "capsule_path": capsule_path,
            "conflict_policy": conflict_policy
        })


# Factory function
def create_client(base_url: str = "http://127.0.0.1:7000", **kwargs) -> UMKClient:
    """Create a UMK client."""
    return UMKClient(base_url, **kwargs)
