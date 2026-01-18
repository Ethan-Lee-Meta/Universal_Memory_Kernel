-- 0008_fix_changeset_op_fk.sql
-- Fix foreign key on changeset_op to point at changeset after 0007 rename.

PRAGMA foreign_keys=OFF;

DROP TRIGGER IF EXISTS trg_no_update_changeset_op;
DROP TRIGGER IF EXISTS trg_no_delete_changeset_op;

ALTER TABLE changeset_op RENAME TO changeset_op_old;

CREATE TABLE IF NOT EXISTS changeset_op (
  op_id        TEXT PRIMARY KEY,
  changeset_id TEXT NOT NULL,
  project_id   TEXT NOT NULL,
  workspace_id TEXT NOT NULL,
  op_kind      TEXT NOT NULL,
  target       TEXT NOT NULL,
  payload_json TEXT NOT NULL DEFAULT '{}',
  created_at   TEXT NOT NULL,
  FOREIGN KEY(changeset_id) REFERENCES changeset(changeset_id) ON DELETE CASCADE,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

INSERT INTO changeset_op(
  op_id, changeset_id, project_id, workspace_id, op_kind, target, payload_json, created_at
)
SELECT
  op_id, changeset_id, project_id, workspace_id, op_kind, target, payload_json, created_at
FROM changeset_op_old;

DROP TABLE changeset_op_old;

CREATE TRIGGER IF NOT EXISTS trg_no_update_changeset_op
BEFORE UPDATE ON changeset_op
BEGIN
  SELECT RAISE(ABORT, 'changeset_op is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_no_delete_changeset_op
BEFORE DELETE ON changeset_op
BEGIN
  SELECT RAISE(ABORT, 'changeset_op is immutable');
END;

PRAGMA foreign_keys=ON;
