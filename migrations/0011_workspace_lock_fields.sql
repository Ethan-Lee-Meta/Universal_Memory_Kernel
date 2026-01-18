-- 0011_workspace_lock_fields.sql
-- Add created_at/released_at to workspace_lock for auditability

ALTER TABLE workspace_lock ADD COLUMN created_at TEXT NOT NULL DEFAULT '';
ALTER TABLE workspace_lock ADD COLUMN released_at TEXT;

UPDATE workspace_lock
SET created_at = updated_at
WHERE created_at = '';
