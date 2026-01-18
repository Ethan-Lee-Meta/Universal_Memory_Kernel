-- UMK 0002_fts.sql
-- Enables Full Text Search for evidence chunks.

CREATE VIRTUAL TABLE IF NOT EXISTS evidence_chunk_fts USING fts5(
    chunk_id UNINDEXED,
    content_text,
    content='evidence_chunk',
    content_rowid='rowid'
);

-- Triggers to keep FTS in sync
CREATE TRIGGER IF NOT EXISTS trg_chunk_ai AFTER INSERT ON evidence_chunk BEGIN
  INSERT INTO evidence_chunk_fts(rowid, chunk_id, content_text)
  VALUES (new.rowid, new.chunk_id, new.content_text);
END;

-- Since evidence_chunk is immutable (from 0001_init.sql), 
-- we only need the INSERT trigger. 
-- But for completeness if we ever allow delete from base table:
CREATE TRIGGER IF NOT EXISTS trg_chunk_ad AFTER DELETE ON evidence_chunk BEGIN
  INSERT INTO evidence_chunk_fts(evidence_chunk_fts, rowid, chunk_id, content_text)
  VALUES('delete', old.rowid, old.chunk_id, old.content_text);
END;

-- Populate existing data if any (scaffold safety)
INSERT INTO evidence_chunk_fts(rowid, chunk_id, content_text)
SELECT rowid, chunk_id, content_text FROM evidence_chunk
WHERE rowid NOT IN (SELECT rowid FROM evidence_chunk_fts);
