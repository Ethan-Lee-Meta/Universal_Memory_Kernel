# UMK MCP Server Guide

UMK implements the Model Context Protocol (MCP), allowing AI assistants (like Claude) to directly interact with your memory kernel.

## Features
- **memory_search**: Search for chunks using hybrid retrieval.
- **memory_build_context**: Create a full context pack for a task.
- **memory_memorize**: Store new information into the kernel.
- **apply_changes**: Apply file modifications transactionally.
- **undo_last**: Revert the last operation.
- **get_run**: Inspect past operation details.

## Running the Server

Use the provided script to start the MCP server over stdio:

```bash
# Ensure UMK API is running first on http://127.0.0.1:7000
./scripts/run-mcp.sh
```

## Configuration

Environment variables:
- `UMK_API_URL`: URL of the main UMK REST API (default: `http://127.0.0.1:7000`)

## Client Integration

To use with an MCP client (e.g., Claude Desktop, Zed), configure it to run the script:

```json
{
  "mcpServers": {
    "umk": {
      "command": "/absolute/path/to/umk/scripts/run-mcp.sh",
      "args": []
    }
  }
}
```
