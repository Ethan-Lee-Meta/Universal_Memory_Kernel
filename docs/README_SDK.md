# UMK Python SDK Guide

The UMK Python SDK provides a clean, typed interface for interacting with the Universal Memory Kernel API.

## Installation

Ensure the `app` package is in your PYTHONPATH.

```bash
export PYTHONPATH=$PYTHONPATH:/path/to/umk
```

## Basic Usage

```python
from app.sdk import create_client, UMKError

# Initialize client
client = create_client("http://127.0.0.1:7000")

try:
    # Check health
    health = client.health()
    print(f"Server status: {health['status']}")

    # Create a project
    project = client.create_project(name="My AI Project", description="An example")
    print(f"Created project: {project.project_id}")

    # Create a workspace
    workspace = client.create_workspace(project.project_id, name="Development", kind="coding")
    
    # 1. Memorize content
    client.memorize(
        project.project_id, 
        workspace.workspace_id,
        messages=[{"role": "user", "content": "The architecture uses a hexagonal pattern."}]
    )
    
    # 2. Search memory
    results = client.search(
        project.project_id, 
        workspace.workspace_id, 
        query="architectural pattern",
        mode="hybrid"
    )
    
    for res in results:
        print(f"Found: {res.content} (score: {res.score})")

    # 3. Build Context Pack for LLM
    context = client.build_context(
        project.project_id, 
        workspace.workspace_id, 
        query="Explain the architecture",
        budget_tokens=2000
    )
    print(f"Context Pack created: {context.contextpack_id}")

except UMKError as e:
    print(f"Error: {e}")
```

## Advanced Features

### Vector Search
The SDK automatically handles vector search if enabled on the server. Just set `mode="vector"` or `mode="hybrid"` in `search()`.

### ChangeSets (Transactional Writes)
```python
# Create a changeset
cs = client.create_changeset(
    project.project_id, 
    workspace.workspace_id,
    summary="Refactor core module",
    diff={"file_ops": [...]}
)

# Apply it
client.apply_changeset(cs.changeset_id)

# Undo if needed
client.undo_last(project.project_id, workspace.workspace_id)
```
