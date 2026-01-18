# UMK (Universal Memory Kernel) Technical Reference

*Generated from codebase analysis (v2.0.0)*

## 1. System Overview

UMK is a robust memory management system built on **FastAPI** and **SQLite**. It allows applications to store, retrieve, and organize information ("memory") using structured pipelines for ingestion (Memorize), retrieval (Search), and context construction (ContextPacks).

### Layered Architecture

The system follows a strict 5-layer architecture to ensure separation of concerns and maintainability.

```mermaid
graph TD
    subgraph "L1: Consumer Layer (Call Layer)"
        SDK[Python SDK]
        Client[External Clients]
    end

    subgraph "L2: Interface Layer (entry)"
        Main[main.py / Middleware]
        Router[Routers (app/routers)]
    end

    subgraph "L3: Service Layer (Business Logic)"
        Svc[Services (app/services)]
        Coord[Coordinators (e.g. Memorize/Run)]
    end

    subgraph "L4: Domain Layer (Extensibility)"
        Plugin[Plugins (app/plugins)]
        Policy[Policy Engine]
    end

    subgraph "L5: Infrastructure & Data"
        DB[(SQLite DB)]
        FS[File System]
        Core[Core (Config/Logging)]
    end

    SDK -->|HTTP/JSON| Main
    Client -->|HTTP/JSON| Main
    Main --> Router
    Router -->|DTOs| Svc
    Svc -->|Strategy| Plugin
    Svc -->|SQL/IO| DB
    Svc -->|IO| FS
    Plugin -->|Config| Policy
```

#### Layer Definitions

1.  **L1: Consumer Layer (Call Layer)**
    *   **Components**: `app/sdk/client.py`, External Apps.
    *   **Role**: Handles request initiation, retries, type validation (client-side), and serialization.
    *   *This is the "Call Layer" that invokes the system.*

2.  **L2: Interface Layer (Router)**
    *   **Components**: `app/routers/*.py`, `app/main.py`.
    *   **Role**: HTTP Request handling, Input Validation (Pydantic), Authentication, Response Formatting (Envelopes). **No complex business logic allowed here.**

3.  **L3: Service Layer (Business Logic)**
    *   **Components**: `app/services/*.py`.
    *   **Role**: The brain of the application. Orchestrates operations (e.g., `memorize_service`, `search_service`), manages transactions, and coordinates between Plugins and Data.

4.  **L4: Domain Layer (Plugins)**
    *   **Components**: `app/plugins/*.py`.
    *   **Role**: Pluggable domain logic (Schema definitions, Extraction rules, Budgeting strategies). This layer is **stateless/pure logic** where possible.

5.  **L5: Infrastructure & Data**
    *   **Components**: `app/db/`, `app/core/`, `umk_data/`.
    *   **Role**: Persistence (SQLite), File Storage, Logging, Configuration.

---

## 2. Integration: Python SDK

The recommended way to integrate is using the typed Python SDK.

**Import**:
```python
from umk.sdk import UMKClient
```

**Initialization**:
```python
client = UMKClient(base_url="http://127.0.0.1:7000")
```

### Key Operations

#### 2.1 Project & Workspace
```python
# Create hierarchy
project = client.create_project(name="MyAssistant", description="Personal AI")
ws = client.create_workspace(project_id=project.project_id, name="Dev", kind="generic")
```

#### 2.2 Ingestion (The Memorize Pipeline)
Submits raw messages/content to be extracted, matched, and stored.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API (/memorize)
    participant E as Extractor Plugin
    participant M as Matcher
    participant D as Decision Engine
    participant DB as SQLite

    C->>A: POST /memorize (Messages)
    A->>E: Extract Candidates
    E-->>A: [Candidates]
    A->>M: Find Matches (Existing items)
    M-->>A: [Matches]
    A->>D: Evaluate (Candidate vs Match)
    D-->>A: Decisions (Merge/Reject/New)
    A->>DB: Create Changeset & Apply
    DB-->>A: commit()
    A-->>C: Result (run_id, changeset_id)
```

```python
messages = [
    {"role": "user", "content": "My favorite color is blue."}
]

# Runs the extraction -> match -> decision pipeline
result = client.memorize(
    project_id=project.project_id,
    workspace_id=ws.workspace_id,
    messages=messages,
    dry_run=False  # Set True to preview decisions without committing
)
# result contains 'run_id', 'changeset_id', 'decisions'
```

#### 2.3 Retrieval (Search)
Search across chunks (text), items (structured), or cards (UI).

```mermaid
flowchart LR
    Query[User Query] --> Router{Search Router}
    
    Router -->|Mode: Lex| FTS[SQLite FTS5]
    Router -->|Mode: Vector| Vec[Vector Store]
    
    FTS --> Results
    Vec --> Results
    
    Results --> Rank[Rerank / Sort]
    Rank --> Final[Final Response]
```

```python
results = client.search(
    project_id=project.project_id,
    workspace_id=ws.workspace_id,
    query="what do they like?",
    mode="hybrid",  # 'lex', 'vector', 'hybrid', 'deep'
    limit=5
)

for r in results:
    print(f"[{r.score}] {r.content}")
```

#### 2.4 Context Construction
Builds a token-budget-aware prompt context ("ContextPack").
```python
pack = client.build_context(
    project_id=project.project_id,
    workspace_id=ws.workspace_id,
    query="Draft a welcome email",
    budget_tokens=2000
)

# Access the structured pack
print(pack.sections)  # e.g., {'core_memory': ..., 'search_results': ...}
print(pack.token_usage)
```

---

## 3. Integration: REST API

If not using Python, call the endpoints code directly.

**Base URL**: `http://127.0.0.1:7000/v1`

### 3.1 `POST /memorize`
**Purpose**: Ingest and store new information.
**Headers**: `X-Request-Id` (optional, for tracing)

**Body**:
```json
{
  "project_id": "proj_...",
  "workspace_id": "ws_...",
  "inputs": {
    "messages": [
      {"role": "user", "content": "..."}
    ]
  },
  "dry_run": false
}
```

### 3.2 `POST /search`
**Purpose**: Retrieve information.

**Body**:
```json
{
  "project_id": "proj_...",
  "workspace_id": "ws_...",
  "query": "search text",
  "options": {
    "mode": "hybrid",
    "top_k": 10,
    "include_debug": true
  },
  "filters": {
    "time": {
      "start": "2024-01-01T00:00:00Z"
    }
  }
}
```

### 3.3 `POST /contextpacks`
**Purpose**: Build prompt context.

**Body**:
```json
{
  "project_id": "proj_...",
  "workspace_id": "ws_...",
  "query": "User query context",
  "budget": {
    "max_tokens": 4000
  }
}
```

---

### 4.2 API Surface Matrix

The following table maps core system capabilities to their respective interfaces.

| Capability Layer | Operation | Python SDK Method | REST Endpoint (HTTP) |
| :--- | :--- | :--- | :--- |
| **System** | Check Health | `client.health()` | `GET /v1/health` |
| | Get Capabilities | `client.capabilities()` | `GET /v1/capabilities` |
| **Project** | Create Project | `client.create_project(...)` | `POST /v1/projects` |
| | Create Workspace | `client.create_workspace(...)` | `POST /v1/projects/{id}/workspaces` |
| **Ingest** | Register Source | `client.register_source(...)` | `POST /v1/sources` |
| | Memorize (Write) | `client.memorize(...)` | `POST /v1/memorize` |
| | Create Changeset | `client.create_changeset(...)` | `POST /v1/changesets` |
| | Apply Changeset | `client.apply_changeset(...)` | `POST /v1/changesets/{id}/apply` |
| **Retrieval** | Search Memory | `client.search(...)` | `POST /v1/search` |
| | Build Context | `client.build_context(...)` | `POST /v1/contextpacks` |
| | Get Chunk | `client.get_chunks(...)` | `GET /v1/chunks` |
| **Ops** | Get Run Info | `client.get_run(...)` | `GET /v1/runs/{id}` |
| | Undo Last | `client.undo_last(...)` | `POST /.../undo_last` |
| **Portability** | Export Capsule | `client.export_capsule(...)` | `POST /v1/capsules/export` |
| | Import Capsule | `client.import_capsule(...)` | `POST /v1/capsules/import` |

---

## 5. Extension System (Plugins)


UMK supports domain-specific logic via plugins located in `app/plugins/`.

### Available Plugin Types
1.  **SchemaPlugin**: Define custom entities and relations.
2.  **ExtractorPlugin**: Custom logic to define parsing text into Candidates.
3.  **ConflictPlugin**: Custom logic to resolve data conflicts (Merge/Replace).
4.  **BudgetPlugin**: Custom logic to allocate tokens in ContextPacks.
5.  **EvaluationPlugin**: Custom logic to score memory quality.

To add a plugin, implement the base class from `app.plugins.base` and register it in `app/main.py` (via `init_plugins()`).
