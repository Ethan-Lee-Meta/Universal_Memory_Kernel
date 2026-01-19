"""
Pytest fixtures and configuration for UMK tests.
"""
import os
import sys
import tempfile
import shutil
from pathlib import Path
from typing import Generator

import pytest

# Add app to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.config import Settings
from app.db.migrate import migrate
from app.services.fs_contract import ensure_umk_root_layout
from app.services.policy_store import DEFAULT_PROJECT_ID, DEFAULT_WORKSPACE_ID, ensure_policy_row


@pytest.fixture(scope="session")
def temp_umk_root() -> Generator[Path, None, None]:
    """
    Create a temporary UMK root directory for testing.
    Shared across all tests in a session.
    """
    temp_dir = Path(tempfile.mkdtemp(prefix="umk_test_"))
    ensure_umk_root_layout(temp_dir)
    migrate(temp_dir)
    
    yield temp_dir
    
    # Cleanup
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def umk_root(temp_umk_root: Path) -> Path:
    """Get the temporary UMK root directory."""
    return temp_umk_root


@pytest.fixture
def db_path(umk_root: Path) -> Path:
    """Get the database path."""
    return umk_root / "db" / "umk.sqlite3"


@pytest.fixture
def db_connection(db_path: Path):
    """Get a database connection for testing."""
    from app.db.conn import connect
    con = connect(db_path)
    yield con
    con.close()


@pytest.fixture
def test_settings(umk_root: Path, monkeypatch) -> Settings:
    """Create test settings with temporary UMK root."""
    monkeypatch.setenv("UMK_ROOT", str(umk_root))
    return Settings(umk_root=umk_root)


@pytest.fixture
def test_project(db_connection) -> dict:
    """Create a test project."""
    from app.core.ids import ulid
    from app.core.timeutil import iso_utc_now
    
    project_id = f"proj_test_{ulid()}"
    now = iso_utc_now()
    
    db_connection.execute(
        "INSERT INTO project(project_id, name, domain, created_at, updated_at) VALUES(?,?,?,?,?);",
        (project_id, "Test Project", "testing", now, now)
    )
    db_connection.commit()
    ensure_policy_row(
        db_connection,
        "pol_default",
        DEFAULT_PROJECT_ID,
        DEFAULT_WORKSPACE_ID,
    )
    db_connection.commit()
    
    return {"project_id": project_id, "name": "Test Project", "domain": "testing"}


@pytest.fixture
def test_workspace(db_connection, test_project, umk_root) -> dict:
    """Create a test workspace."""
    from app.core.ids import ulid
    from app.core.timeutil import iso_utc_now
    from app.services.fs_contract import init_workspace_state
    
    workspace_id = f"ws_test_{ulid()}"
    project_id = test_project["project_id"]
    now = iso_utc_now()
    
    db_connection.execute(
        "INSERT INTO workspace(workspace_id, project_id, name, kind, created_at, updated_at) VALUES(?,?,?,?,?,?);",
        (workspace_id, project_id, "Test Workspace", "generic", now, now)
    )
    db_connection.commit()
    
    init_workspace_state(umk_root, project_id, workspace_id)
    
    return {"workspace_id": workspace_id, "project_id": project_id, "name": "Test Workspace"}


@pytest.fixture
def test_policy(db_connection, test_workspace) -> dict:
    """Create a test policy."""
    import json
    import hashlib
    from app.core.ids import ulid
    from app.core.timeutil import iso_utc_now
    
    policy_id = f"pol_test_{ulid()}"
    content = {"pack": {"mode": "generic"}, "version": "1.0"}
    content_json = json.dumps(content, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(content_json.encode()).hexdigest()
    now = iso_utc_now()
    
    db_connection.execute(
        """
        INSERT INTO policy(
            policy_id, project_id, workspace_id, name, type,
            version, policy_json, policy_digest, is_active,
            created_at, updated_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?);
        """,
        (
            policy_id,
            test_workspace["project_id"],
            test_workspace["workspace_id"],
            policy_id,
            "pack",
            "1.0",
            content_json,
            digest,
            1,
            now,
            now,
        )
    )
    db_connection.commit()
    
    return {
        "policy_id": policy_id,
        "version": "1.0",
        "content": content,
        "digest": digest,
        "project_id": test_workspace["project_id"],
        "workspace_id": test_workspace["workspace_id"],
    }


@pytest.fixture
def test_source(db_connection, test_project, test_workspace, umk_root) -> dict:
    """Create a test source with content."""
    from app.core.ids import ulid
    from app.core.timeutil import iso_utc_now
    from app.services.source_freeze import freeze_source_text
    
    source_id = f"src_test_{ulid()}"
    project_id = test_project["project_id"]
    workspace_id = test_workspace["workspace_id"]
    content = "This is test content for the source. It contains multiple sentences for testing."
    now = iso_utc_now()
    
    h, size, raw_rel, man_rel = freeze_source_text(
        umk_root,
        source_id=source_id,
        project_id=project_id,
        workspace_id=workspace_id,
        uri="test://source",
        title="Test Source",
        content_text=content,
        captured_at=now,
    )
    
    db_connection.execute(
        "INSERT INTO source(source_id, project_id, workspace_id, type, uri, captured_at, captured_by, content_hash, "
        "size_bytes, raw_relpath, manifest_relpath, title, meta_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?);",
        (source_id, project_id, workspace_id, "text", "test://source", now, "test", h, size, raw_rel, man_rel, "Test Source", "{}")
    )
    db_connection.commit()
    
    return {
        "source_id": source_id,
        "project_id": project_id,
        "workspace_id": workspace_id,
        "content": content,
        "content_hash": h,
    }


# FastAPI test client fixture
@pytest.fixture
def client(test_settings, monkeypatch):
    """Create a test client for the FastAPI app."""
    from fastapi.testclient import TestClient
    
    # Set environment before importing app
    monkeypatch.setenv("UMK_ROOT", str(test_settings.umk_root))
    
    # Import app after setting environment
    from app.main import app
    
    with TestClient(app) as client:
        yield client
