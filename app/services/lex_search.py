from __future__ import annotations
import sqlite3
import re
from typing import List, Tuple, Dict, Any

_TOK = re.compile(r"[A-Za-z0-9]+", re.UNICODE)

def _normalize_fts_query(q: str) -> str:
    raw = (q or "").strip()
    toks = _TOK.findall(raw)
    # "FOO_FUNC" -> "FOO FUNC" (AND)
    return " ".join(toks) if toks else raw

def lex_search_chunks(
    con: sqlite3.Connection,
    project_id: str,
    workspace_id: str,
    query: str,
    top_k: int = 5,
    kinds: List[str] | None = None,
) -> List[Tuple[str, float, str]]:
    """
    Performs FTS search on chunks in a workspace.
    Returns List of (chunk_id, score, snippet).
    """
    q = _normalize_fts_query(query)
    if not q:
        return []

    kinds = [k for k in (kinds or []) if k]
    try:
        if kinds:
            placeholders = ",".join(["?"] * len(kinds))
            sql = f"""
            SELECT f.chunk_id, bm25(fts_chunks) AS score,
                   snippet(fts_chunks, 4, '[[', ']]', '...', 20)
            FROM fts_chunks f
            JOIN source s ON f.source_id = s.source_id
            WHERE f.project_id = ? AND f.workspace_id = ? AND fts_chunks MATCH ?
              AND s.type IN ({placeholders})
            ORDER BY score
            LIMIT ?
            """
            params = [project_id, workspace_id, q] + kinds + [int(top_k)]
        else:
            sql = """
            SELECT f.chunk_id, bm25(fts_chunks) AS score,
                   snippet(fts_chunks, 4, '[[', ']]', '...', 20)
            FROM fts_chunks f
            WHERE f.project_id = ? AND f.workspace_id = ? AND fts_chunks MATCH ?
            ORDER BY score
            LIMIT ?
            """
            params = [project_id, workspace_id, q, int(top_k)]
        cur = con.execute(sql, tuple(params))
        rows = cur.fetchall()
        out = [(r[0], float(r[1]), str(r[2] or "")) for r in rows]
        if out:
            return out
    except sqlite3.OperationalError:
        pass

    # fallback to legacy FTS table if present
    try:
        if kinds:
            placeholders = ",".join(["?"] * len(kinds))
            sql = f"""
            SELECT c.chunk_id, rank, snippet(evidence_chunk_fts, 1, '[[', ']]', '...', 20)
            FROM evidence_chunk_fts f
            JOIN evidence_chunk c ON f.rowid = c.rowid
            JOIN source s ON c.source_id = s.source_id
            WHERE c.project_id = ? AND c.workspace_id = ? AND evidence_chunk_fts MATCH ?
              AND s.type IN ({placeholders})
            ORDER BY rank
            LIMIT ?
            """
            params = [project_id, workspace_id, q] + kinds + [int(top_k)]
        else:
            sql = """
            SELECT c.chunk_id, rank, snippet(evidence_chunk_fts, 1, '[[', ']]', '...', 20)
            FROM evidence_chunk_fts f
            JOIN evidence_chunk c ON f.rowid = c.rowid
            WHERE c.project_id = ? AND c.workspace_id = ? AND evidence_chunk_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            """
            params = [project_id, workspace_id, q, int(top_k)]
        cur = con.execute(sql, tuple(params))
        rows = cur.fetchall()
        out = [(r[0], float(r[1]), str(r[2] or "")) for r in rows]
        if out:
            return out
    except sqlite3.OperationalError:
        pass

    # fallback LIKE
    like_q = f"%{(query or '').strip()}%"
    if kinds:
        placeholders = ",".join(["?"] * len(kinds))
        sql = (
            "SELECT c.chunk_id, 0.0 AS score, substr(c.content_text, 1, 240) AS snippet "
            "FROM evidence_chunk c JOIN source s ON c.source_id = s.source_id "
            f"WHERE c.project_id=? AND c.workspace_id=? AND c.content_text LIKE ? AND s.type IN ({placeholders}) "
            "ORDER BY c.created_at ASC LIMIT ?;"
        )
        params = [project_id, workspace_id, like_q] + kinds + [int(top_k)]
    else:
        sql = (
            "SELECT chunk_id, 0.0 AS score, substr(content_text, 1, 240) AS snippet "
            "FROM evidence_chunk WHERE project_id=? AND workspace_id=? AND content_text LIKE ? "
            "ORDER BY created_at ASC LIMIT ?;"
        )
        params = [project_id, workspace_id, like_q, int(top_k)]
    cur = con.execute(sql, tuple(params))
    rows = cur.fetchall()
    return [(r[0], float(r[1]), str(r[2] or "")) for r in rows]


def lex_search_item_versions(
    con: sqlite3.Connection,
    project_id: str,
    workspace_id: str,
    query: str,
    top_k: int = 5,
    kinds: List[str] | None = None,
    scope: str | None = None,
) -> List[Dict[str, Any]]:
    q = _normalize_fts_query(query)
    if not q:
        return []
    kinds = [k for k in (kinds or []) if k]
    params: List[Any] = [project_id, workspace_id, q]
    where = ""
    if kinds:
        placeholders = ",".join(["?"] * len(kinds))
        where += f" AND i.kind IN ({placeholders})"
        params.extend(kinds)
    if scope:
        where += " AND i.scope = ?"
        params.append(scope)
    params.append(int(top_k))

    try:
        sql = f"""
        SELECT f.version_id, f.item_id, bm25(fts_item_versions) AS score,
               snippet(fts_item_versions, 5, '[[', ']]', '...', 20) AS snippet,
               v.created_at, i.kind, i.scope
        FROM fts_item_versions f
        JOIN memory_item_version v ON f.version_id = v.version_id
        JOIN memory_item i ON f.item_id = i.item_id
        WHERE f.project_id = ? AND f.workspace_id = ? AND fts_item_versions MATCH ?{where}
        ORDER BY score
        LIMIT ?
        """
        cur = con.execute(sql, tuple(params))
        rows = cur.fetchall()
        return [
            {
                "version_id": r[0],
                "item_id": r[1],
                "score": float(r[2]),
                "snippet": str(r[3] or ""),
                "created_at": r[4],
                "kind": r[5],
                "scope": r[6],
            }
            for r in rows
        ]
    except sqlite3.OperationalError:
        pass

    # fallback LIKE
    like_q = f"%{(query or '').strip()}%"
    params = [project_id, workspace_id, like_q]
    where = ""
    if kinds:
        placeholders = ",".join(["?"] * len(kinds))
        where += f" AND i.kind IN ({placeholders})"
        params.extend(kinds)
    if scope:
        where += " AND i.scope = ?"
        params.append(scope)
    params.append(int(top_k))
    sql = f"""
    SELECT v.version_id, v.item_id, 0.0 AS score,
           substr(v.payload_text, 1, 240) AS snippet,
           v.created_at, i.kind, i.scope
    FROM memory_item_version v
    JOIN memory_item i ON v.item_id = i.item_id
    WHERE v.project_id = ? AND v.workspace_id = ? AND v.payload_text LIKE ?{where}
    ORDER BY v.created_at DESC
    LIMIT ?
    """
    cur = con.execute(sql, tuple(params))
    rows = cur.fetchall()
    return [
        {
            "version_id": r[0],
            "item_id": r[1],
            "score": float(r[2]),
            "snippet": str(r[3] or ""),
            "created_at": r[4],
            "kind": r[5],
            "scope": r[6],
        }
        for r in rows
    ]


def lex_search_card_versions(
    con: sqlite3.Connection,
    project_id: str,
    workspace_id: str,
    query: str,
    top_k: int = 5,
    kinds: List[str] | None = None,
) -> List[Dict[str, Any]]:
    q = _normalize_fts_query(query)
    if not q:
        return []
    kinds = [k for k in (kinds or []) if k]
    params: List[Any] = [project_id, workspace_id, q]
    where = ""
    if kinds:
        placeholders = ",".join(["?"] * len(kinds))
        where += f" AND c.category IN ({placeholders})"
        params.extend(kinds)
    params.append(int(top_k))

    try:
        sql = f"""
        SELECT f.version_id, f.card_id, bm25(fts_card_versions) AS score,
               snippet(fts_card_versions, 5, '[[', ']]', '...', 20) AS snippet,
               v.created_at, c.category
        FROM fts_card_versions f
        JOIN memory_card_version v ON f.version_id = v.version_id
        JOIN memory_card c ON f.card_id = c.card_id
        WHERE f.project_id = ? AND f.workspace_id = ? AND fts_card_versions MATCH ?{where}
        ORDER BY score
        LIMIT ?
        """
        cur = con.execute(sql, tuple(params))
        rows = cur.fetchall()
        return [
            {
                "version_id": r[0],
                "card_id": r[1],
                "score": float(r[2]),
                "snippet": str(r[3] or ""),
                "created_at": r[4],
                "category": r[5],
            }
            for r in rows
        ]
    except sqlite3.OperationalError:
        pass

    # fallback LIKE
    like_q = f"%{(query or '').strip()}%"
    params = [project_id, workspace_id, like_q]
    where = ""
    if kinds:
        placeholders = ",".join(["?"] * len(kinds))
        where += f" AND c.category IN ({placeholders})"
        params.extend(kinds)
    params.append(int(top_k))
    sql = f"""
    SELECT v.version_id, v.card_id, 0.0 AS score,
           substr(v.summary_text || '\n' || v.markdown, 1, 240) AS snippet,
           v.created_at, c.category
    FROM memory_card_version v
    JOIN memory_card c ON v.card_id = c.card_id
    WHERE v.project_id = ? AND v.workspace_id = ? AND (v.summary_text LIKE ? OR v.markdown LIKE ?){where}
    ORDER BY v.created_at DESC
    LIMIT ?
    """
    params.insert(3, like_q)
    cur = con.execute(sql, tuple(params))
    rows = cur.fetchall()
    return [
        {
            "version_id": r[0],
            "card_id": r[1],
            "score": float(r[2]),
            "snippet": str(r[3] or ""),
            "created_at": r[4],
            "category": r[5],
        }
        for r in rows
    ]

def load_chunk_rows(
    con: sqlite3.Connection,
    chunk_ids: List[str]
) -> Dict[str, Dict[str, Any]]:
    """Loads full metadata rows for given chunk IDs."""
    if not chunk_ids:
        return {}

    placeholders = ",".join(["?" for _ in chunk_ids])
    sql = f"""
    SELECT c.*, s.type AS source_type
    FROM evidence_chunk c
    JOIN source s ON c.source_id = s.source_id
    WHERE c.chunk_id IN ({placeholders})
    """

    cur = con.execute(sql, tuple(chunk_ids))
    cols = [column[0] for column in cur.description]

    results = {}
    for row in cur.fetchall():
        d = dict(zip(cols, row))
        results[str(d["chunk_id"])] = d

    return results
