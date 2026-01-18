-- 0007_changeset_status.sql
-- Expand changeset status enum to include approved/undone

PRAGMA foreign_keys=OFF;

ALTER TABLE changeset RENAME TO changeset_old;

CREATE TABLE IF NOT EXISTS changeset (
  changeset_id     TEXT PRIMARY KEY,
  project_id       TEXT NOT NULL,
  workspace_id     TEXT NOT NULL,
  summary          TEXT NOT NULL,
  status           TEXT NOT NULL CHECK (status IN ('draft','approved','applied','rejected','undone')),
  diff_json        TEXT NOT NULL,
  created_at       TEXT NOT NULL,
  applied_at       TEXT,
  applied_run_id   TEXT,
  FOREIGN KEY(project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  FOREIGN KEY(workspace_id) REFERENCES workspace(workspace_id) ON DELETE CASCADE
);

INSERT INTO changeset(
  changeset_id, project_id, workspace_id, summary, status,
  diff_json, created_at, applied_at, applied_run_id
)
SELECT
  changeset_id, project_id, workspace_id, summary, status,
  diff_json, created_at, applied_at, applied_run_id
FROM changeset_old;

DROP TABLE changeset_old;

CREATE INDEX IF NOT EXISTS idx_changeset_status
  ON changeset(project_id, workspace_id, status);

PRAGMA foreign_keys=ON;
