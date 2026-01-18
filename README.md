# UMK — Universal Memory Kernel (v1.0 Feature Complete)

The Universal Memory Kernel (UMK) is a local-first, portable, and governed memory system for AI agents.

## Features
- **Project Structure**: Multi-tenant Project > Workspace model.
- **Evidence Management**: Immutable sourcing and chunking of text data.
- **Retrieval**: Hybrid (FTS + Vector) search, Deep Retrieval (Iterative), and Reranking.
- **Context Construction**: Budget-aware Context Packs for LLMs.
- **Governance**: "Memorize" pipeline with Policy, Extraction, and Conflict Detection.
- **Transactional Writes**: Git-like ChangeSets with Apply/Undo.
- **Portability**: Export/Import Workspaces as signed/encrypted Capsules.
- **Time Intelligence**: Temporal Store for event timelines.
- **Graph Intelligence**: Knowledge Graph (Entity/Edge) management.
- **Plugins**: Customizable domain logic (Coding, Novel, etc.).

## Quick Start

### 1) Setup
```bash
# Windows
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 2) Run Server
```powershell
# Windows PowerShell
./scripts/run-server.ps1
```
Or Bash:
```bash
./scripts/run-server.sh
```

### 3) Use SDK
See `docs/README_SDK.md` for Python SDK usage.

### 4) MCP Server (for Claude/Zed)
See `docs/README_MCP.md` for Model Context Protocol setup.

## Architecture
- **API**: FastAPI (port 7000)
- **Data**: SQLite (WAL mode) + File System (Canonical format)
- **Spec**: See `docs/acceptance-spec.md` and `docs/plan.md`

## Verification
Run the full gate suite to verify system integrity:
```bash
./scripts/gate-all.sh --base-url http://127.0.0.1:7000 --umk-root ./umk_data
```

On Windows PowerShell you can run the same suite with `gate-all.ps1`. If you see a “not digitally signed” error, PowerShell’s execution policy is blocking unsigned scripts. In that case temporarily relax the policy in the current session (no admin rights required) before invoking the runner:
```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope Process
.\scripts\gate-all.ps1
```
`RemoteSigned` lets local scripts run while still enforcing signatures on remote downloads; you can also use `Bypass` if needed.
