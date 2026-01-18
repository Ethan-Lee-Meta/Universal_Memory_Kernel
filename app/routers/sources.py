"""
Sources router (Strictly aligned with OpenAPI v2)
"""
import json
import hashlib
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ..core.schemas import (
    AddSourceRequest, AddSourceEnvelope, AddSourceData, NormStatus,
    IngestSourceRequest, IngestSourceEnvelope, IngestSourceData, IngestStatus,
    ListSourcesEnvelope, ListSourcesData, Source, Page,
    ListChunksEnvelope, ListChunksData, Chunk, TrustLevel,
    SourceType
)
from ..core.config import load_settings
from ..core.ids import ulid
from ..core.timeutil import iso_utc_now, iso_to_int
from ..db.conn import connect
from ..services.files import atomic_write_json
from ..services.vector_store import get_vector_store, get_embedding_service
from ..core.response import error_envelope
from ..core.response import success_envelope
from ..dependencies import get_idempotency_key
from ..services.idempotency import check_idempotency, store_idempotency
import sqlite3

router = APIRouter(prefix="/v1", tags=["Sources"])

def _request_id(req: Request) -> str:
    rid = (req.headers.get("X-Request-Id") or "").strip()
    return rid if rid else f"srv-{ulid()}"

def _parse_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        return max(int(cursor), 0)
    except ValueError:
        return 0

def _error(rid: str, code: str, message: str, status_code: int, details: dict = {}) -> JSONResponse:
    return error_envelope(
        rid,
        code,
        message,
        status_code=status_code,
        details=details,
        retryable=status_code >= 500,
    )

def _sha256(b: bytes) -> str:
    return f"sha256:{hashlib.sha256(b).hexdigest()}"

@router.post("/sources", response_model=AddSourceEnvelope)
def add_source(request: Request, body: AddSourceRequest):
    """Add a source (freeze raw copy)"""
    rid = _request_id(request)
    idem_key = get_idempotency_key(request)
    s = load_settings()
    db_path = s.umk_root / "db" / "umk.sqlite3"
    
    source_id = f"src_{ulid()}"
    content_bytes = (body.content_text or "").encode("utf-8")
    content_hash = _sha256(content_bytes)
    
    con = connect(db_path)
    try:
        resp, request_hash = check_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="addSource",
            idempotency_key=idem_key,
            request_payload=body.model_dump(),
            request_id=rid,
        )
        if resp:
            return resp

        # Check duplicate
        dup = con.execute(
            "SELECT source_id FROM source WHERE project_id=? AND workspace_id=? AND content_hash=?;",
            (body.project_id, body.workspace_id, content_hash)
        ).fetchone()
        
        if dup:
            payload = success_envelope(
                rid,
                AddSourceData(
                    source_id=dup["source_id"],
                    content_hash=content_hash,
                    norm_status=NormStatus.ready,
                ).model_dump(),
            )
            store_idempotency(
                con,
                project_id=body.project_id,
                workspace_id=body.workspace_id,
                operation_id="addSource",
                idempotency_key=idem_key,
                request_hash=request_hash,
                status_code=200,
                response_payload=payload,
            )
            con.commit()
            return JSONResponse(content=payload)
        
        now = iso_utc_now()
        
        # Filesystem freeze
        source_dir = s.umk_root / "sources" / source_id
        source_dir.mkdir(parents=True, exist_ok=True)
        
        raw_rel = f"sources/{source_id}/raw.txt"
        manifest_rel = f"sources/{source_id}/manifest.json"
        
        (source_dir / "raw.txt").write_bytes(content_bytes)
        
        manifest = {
            "source_id": source_id,
            "project_id": body.project_id,
            "workspace_id": body.workspace_id,
            "type": body.type.value,
            "uri": body.uri,
            "title": body.title,
            "content_hash": content_hash,
            "size_bytes": len(content_bytes),
            "captured_at": now,
            "format_version": "v1"
        }
        atomic_write_json(source_dir / "manifest.json", manifest)
        
        try:
             con.execute(
                """INSERT INTO source(source_id, project_id, workspace_id, type, uri, 
                   captured_at, captured_by, content_hash, size_bytes, raw_relpath, 
                   manifest_relpath, title, meta_json) 
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?);""",
                (source_id, body.project_id, body.workspace_id, body.type.value, body.uri, now, "api",
                 content_hash, len(content_bytes), raw_rel, manifest_rel, 
                 body.title, "{}")
            )
             con.commit()
        except sqlite3.IntegrityError as e:
            from ..core.logging import get_logger
            logger = get_logger("umk.api")
            logger.error(f"IntegrityError in add_source: {e}", exc_info=True)
            return _error(rid, "UMK_ERR_CONFLICT", str(e), 409, {"project_id": body.project_id})
            
    finally:
        con.close()
        
    payload = success_envelope(
        rid,
        AddSourceData(
            source_id=source_id,
            content_hash=content_hash,
            norm_status=NormStatus.pending,
        ).model_dump(),
    )
    con = connect(db_path)
    try:
        store_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="addSource",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        con.commit()
    finally:
        con.close()
    return JSONResponse(content=payload)

@router.post("/sources/{source_id}/ingest", response_model=IngestSourceEnvelope)
def ingest_source(source_id: str, request: Request, body: IngestSourceRequest):
    """Ingest source - text chunking + vector indexing"""
    rid = _request_id(request)
    idem_key = get_idempotency_key(request)
    
    s = load_settings()
    db_path = s.umk_root / "db" / "umk.sqlite3"
    con = connect(db_path)
    
    try:
        # Check source exists
        row = con.execute("SELECT raw_relpath, project_id, workspace_id FROM source WHERE source_id=?", (source_id,)).fetchone()
        if not row:
            return _error(rid, "UMK_ERR_NOT_FOUND", "source not found", 404)

        resp, request_hash = check_idempotency(
            con,
            project_id=row["project_id"],
            workspace_id=row["workspace_id"],
            operation_id="ingestSource",
            idempotency_key=idem_key,
            request_payload={"source_id": source_id, **body.model_dump()},
            request_id=rid,
        )
        if resp:
            return resp
        
        project_id = row["project_id"]
        workspace_id = row["workspace_id"]
        
        raw_path = s.umk_root / row["raw_relpath"]
        if not raw_path.exists():
            return _error(rid, "UMK_ERR_INTERNAL", "source file missing", 500)
            
        text = raw_path.read_text(encoding="utf-8")
        
        # Chunking
        # Chunking
        from ..services.text_chunker import chunk_text
        chunks = chunk_text(text, max_chars=body.options.max_chars, overlap_chars=body.options.overlap_chars)
        
        # Vector Services
        emb_svc = get_embedding_service()
        vec_store = get_vector_store(s.umk_root)
        
        count = 0
        now = iso_utc_now()
        run_id = f"run_{ulid()}"
        
        vectors_to_upsert = []
        
        for i, chunk in enumerate(chunks):
            chunk_id = f"chk_{ulid()}"
            # Use pre-computed hash from chunker
            chunk_hash = f"sha256:{chunk.content_hash}" 
            con.execute(
                """INSERT INTO evidence_chunk(chunk_id, source_id, project_id, workspace_id,
                   ordinal, content_text, token_estimate, created_at, content_hash, locator_json)
                   VALUES(?,?,?,?,?,?,?,?,?,?);""",
                (chunk_id, source_id, project_id, workspace_id,
                 chunk.ordinal, chunk.text, chunk.token_estimate, now, chunk_hash, "{}")
            )
            
            # Prepare for embedding
            if emb_svc.is_available():
                vec = emb_svc.embed(chunk.text)
                metadata = {
                    "project_id": project_id,
                    "workspace_id": workspace_id,
                    "source_id": source_id,
                    "chunk_id": chunk_id,
                    "ordinal": chunk.ordinal,
                    "snippet": chunk.text[:100]
                }
                vectors_to_upsert.append((chunk_id, vec, metadata))
                
            count += 1
            
        con.commit()
        
        # Batch Upsert Vectors
        for cid, vec, meta in vectors_to_upsert:
             vec_store.upsert(cid, vec, meta)
        
        payload = success_envelope(
            rid,
            IngestSourceData(
                run_id=run_id,
                status=IngestStatus.succeeded,
                chunks_created=count,
            ).model_dump(),
        )
        store_idempotency(
            con,
            project_id=project_id,
            workspace_id=workspace_id,
            operation_id="ingestSource",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        con.commit()
        return JSONResponse(content=payload)
        
    except Exception as e:
        from ..core.logging import get_logger
        logger = get_logger("umk.api")
        logger.error(f"Error in ingest_source: {e}", exc_info=True)
        return _error(rid, "UMK_ERR_INTERNAL", str(e), 500)
    finally:
        con.close()

@router.get("/sources", response_model=ListSourcesEnvelope)
def list_sources(
    request: Request,
    project_id: str,
    workspace_id: str,
    limit: int = 50,
    cursor: str = None,
    sort: str = "captured_at:desc",
):
    """List sources"""
    rid = _request_id(request)
    s = load_settings()
    db_path = s.umk_root / "db" / "umk.sqlite3"
    con = connect(db_path)
    try:
        order_field = "captured_at"
        order_dir = "DESC"
        if sort:
            parts = sort.split(":")
            if parts[0] in ("captured_at", "title", "source_id"):
                order_field = parts[0]
            if len(parts) > 1 and parts[1].lower() == "asc":
                order_dir = "ASC"
        offset = _parse_cursor(cursor)
        rows = con.execute(
            f"""SELECT source_id, project_id, workspace_id, type, uri, title, captured_at, content_hash 
               FROM source WHERE project_id=? AND workspace_id=?
               ORDER BY {order_field} {order_dir} LIMIT ? OFFSET ?""",
            (project_id, workspace_id, limit + 1, offset)
        ).fetchall()
        has_more = len(rows) > limit
        if has_more:
            rows = rows[:limit]
        
        items = []
        for r in rows:
            items.append(Source(
                source_id=r["source_id"],
                project_id=r["project_id"],
                workspace_id=r["workspace_id"],
                type=SourceType(r["type"]),
                uri=r["uri"],
                title=r["title"],
                captured_at=iso_to_int(r["captured_at"]),
                content_hash=r["content_hash"],
                norm_status=NormStatus.ready
            ))
            
        next_cursor = str(offset + limit) if has_more else None
        return ListSourcesEnvelope(
            request_id=rid,
            data=ListSourcesData(
                items=items,
                page=Page(limit=limit, cursor=cursor, next_cursor=next_cursor, has_more=has_more)
            )
        )
    finally:
        con.close()


@router.get("/chunks", response_model=ListChunksEnvelope)
def list_chunks(
    request: Request,
    project_id: str,
    workspace_id: str,
    source_id: str = None,
    limit: int = 50,
    cursor: str = None,
    sort: str = "created_at:desc",
):
    """List evidence chunks"""
    rid = _request_id(request)
    s = load_settings()
    db_path = s.umk_root / "db" / "umk.sqlite3"
    con = connect(db_path)
    try:
        order_field = "created_at"
        order_dir = "DESC"
        if sort:
            parts = sort.split(":")
            if parts[0] in ("created_at", "ordinal"):
                order_field = parts[0]
            if len(parts) > 1 and parts[1].lower() == "asc":
                order_dir = "ASC"

        params = [project_id, workspace_id]
        where = "project_id=? AND workspace_id=?"
        if source_id:
            where += " AND source_id=?"
            params.append(source_id)
        offset = _parse_cursor(cursor)
        sql = f"""
        SELECT chunk_id, source_id, ordinal, token_estimate, locator_json
        FROM evidence_chunk
        WHERE {where}
        ORDER BY {order_field} {order_dir}
        LIMIT ? OFFSET ?
        """
        params.extend([limit + 1, offset])
        rows = con.execute(sql, tuple(params)).fetchall()
        has_more = len(rows) > limit
        if has_more:
            rows = rows[:limit]
        items = []
        for r in rows:
            locator = {}
            try:
                locator = json.loads(r["locator_json"] or "{}")
            except Exception:
                locator = {}
            items.append(Chunk(
                chunk_id=r["chunk_id"],
                source_id=r["source_id"],
                ordinal=r["ordinal"],
                token_estimate=r["token_estimate"],
                locator=locator,
                trust_level=TrustLevel.user,
            ))

        next_cursor = str(offset + limit) if has_more else None
        return ListChunksEnvelope(
            request_id=rid,
            data=ListChunksData(
                items=items,
                page=Page(limit=limit, cursor=cursor, next_cursor=next_cursor, has_more=has_more),
            ),
        )
    finally:
        con.close()
