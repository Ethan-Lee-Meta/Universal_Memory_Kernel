#!/usr/bin/env python3
"""
UMK MCP Server - Model Context Protocol server for UMK.
Provides memory tools via stdio for LLM integration.

Usage:
    python -m umk.mcp.server
    
Or via script:
    scripts/run-mcp.sh
"""
import sys
import json
import asyncio
import traceback
from typing import Any, Dict, List, Optional
import logging

# Configure logging to stderr (stdout is for MCP protocol)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr
)
logger = logging.getLogger("umk.mcp")

# MCP Protocol implementation
MCP_VERSION = "2024-11-05"


class MCPServer:
    """
    MCP Server implementation using JSON-RPC 2.0 over stdio.
    """
    
    def __init__(self, api_base_url: str = "http://127.0.0.1:7000"):
        self.api_base = api_base_url.rstrip("/")
        self.initialized = False
        self.capabilities = {}
        
    async def start(self):
        """Start the MCP server, reading from stdin and writing to stdout."""
        logger.info("UMK MCP Server starting...")
        
        reader = asyncio.StreamReader()
        protocol = asyncio.StreamReaderProtocol(reader)
        await asyncio.get_event_loop().connect_read_pipe(lambda: protocol, sys.stdin)
        
        while True:
            try:
                line = await reader.readline()
                if not line:
                    break
                
                line = line.decode('utf-8').strip()
                if not line:
                    continue
                
                request = json.loads(line)
                response = await self.handle_request(request)
                
                if response:
                    self._write_response(response)
                    
            except json.JSONDecodeError as e:
                logger.error(f"Invalid JSON: {e}")
                self._write_error(-32700, "Parse error", None)
            except Exception as e:
                logger.error(f"Error: {e}\n{traceback.format_exc()}")
                self._write_error(-32603, str(e), None)
    
    def _write_response(self, response: Dict):
        """Write JSON-RPC response to stdout."""
        output = json.dumps(response, ensure_ascii=False)
        sys.stdout.write(output + "\n")
        sys.stdout.flush()
    
    def _write_error(self, code: int, message: str, request_id: Any):
        """Write JSON-RPC error response."""
        self._write_response({
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": code, "message": message}
        })
    
    async def handle_request(self, request: Dict) -> Optional[Dict]:
        """Handle incoming JSON-RPC request."""
        request_id = request.get("id")
        method = request.get("method", "")
        params = request.get("params", {})
        
        logger.debug(f"Request: {method}")
        
        # MCP Lifecycle methods
        if method == "initialize":
            return await self._handle_initialize(request_id, params)
        elif method == "initialized":
            self.initialized = True
            return None  # Notification, no response
        elif method == "shutdown":
            return {"jsonrpc": "2.0", "id": request_id, "result": {}}
        
        # Tool methods
        elif method == "tools/list":
            return await self._handle_list_tools(request_id)
        elif method == "tools/call":
            return await self._handle_call_tool(request_id, params)
        
        # Resource methods
        elif method == "resources/list":
            return await self._handle_list_resources(request_id)
        elif method == "resources/read":
            return await self._handle_read_resource(request_id, params)
        
        else:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"}
            }
    
    async def _handle_initialize(self, request_id: Any, params: Dict) -> Dict:
        """Handle initialize request."""
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": MCP_VERSION,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                },
                "serverInfo": {
                    "name": "umk-memory",
                    "version": "1.0.0",
                }
            }
        }
    
    async def _handle_list_tools(self, request_id: Any) -> Dict:
        """List available MCP tools."""
        tools = [
            {
                "name": "memory_search",
                "description": "Search memory for relevant chunks using lexical or hybrid search",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string", "description": "Project ID"},
                        "workspace_id": {"type": "string", "description": "Workspace ID"},
                        "query": {"type": "string", "description": "Search query"},
                        "mode": {"type": "string", "enum": ["lex", "vector", "hybrid"], "default": "lex"},
                        "limit": {"type": "integer", "default": 10},
                    },
                    "required": ["project_id", "workspace_id", "query"]
                }
            },
            {
                "name": "memory_build_context",
                "description": "Build a context pack with relevant memory for LLM consumption",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "workspace_id": {"type": "string"},
                        "task_type": {"type": "string"},
                        "query": {"type": "string"},
                        "budget_tokens": {"type": "integer", "default": 8000},
                    },
                    "required": ["project_id", "workspace_id", "query"]
                }
            },
            {
                "name": "memory_memorize",
                "description": "Memorize new information (dry_run by default)",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "workspace_id": {"type": "string"},
                        "inputs": {
                            "type": "object",
                            "properties": {
                                "messages": {"type": "array"},
                                "source_ids": {"type": "array"},
                            }
                        },
                        "dry_run": {"type": "boolean", "default": True},
                    },
                    "required": ["project_id", "workspace_id", "inputs"]
                }
            },
            {
                "name": "apply_changes",
                "description": "Apply a changeset to canonical storage",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "changeset_id": {"type": "string"},
                    },
                    "required": ["changeset_id"]
                }
            },
            {
                "name": "undo_last",
                "description": "Undo the last applied changeset",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "workspace_id": {"type": "string"},
                    },
                    "required": ["project_id", "workspace_id"]
                }
            },
            {
                "name": "get_run",
                "description": "Get details of a specific run",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "run_id": {"type": "string"},
                    },
                    "required": ["run_id"]
                }
            },
        ]
        
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"tools": tools}
        }
    
    async def _handle_call_tool(self, request_id: Any, params: Dict) -> Dict:
        """Execute a tool call."""
        tool_name = params.get("name", "")
        arguments = params.get("arguments", {})
        
        try:
            result = await self._execute_tool(tool_name, arguments)
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}]
                }
            }
        except Exception as e:
            logger.error(f"Tool error: {e}")
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {str(e)}"}],
                    "isError": True
                }
            }
    
    async def _execute_tool(self, tool_name: str, args: Dict) -> Dict:
        """Execute tool by calling UMK REST API."""
        import urllib.request
        import urllib.error
        
        endpoint_map = {
            "memory_search": ("POST", "/v1/search"),
            "memory_build_context": ("POST", "/v1/contextpacks"),
            "memory_memorize": ("POST", "/v1/memorize"),
            "apply_changes": ("POST", lambda a: f"/v1/changesets/{a.get('changeset_id')}/apply"),
            "undo_last": ("POST", lambda a: f"/v1/projects/{a.get('project_id')}/workspaces/{a.get('workspace_id')}/undo_last"),
            "get_run": ("GET", lambda a: f"/v1/runs/{a.get('run_id')}"),
        }
        
        if tool_name not in endpoint_map:
            raise ValueError(f"Unknown tool: {tool_name}")
        
        method, endpoint = endpoint_map[tool_name]
        
        if callable(endpoint):
            url = self.api_base + endpoint(args)
        else:
            url = self.api_base + endpoint
        
        headers = {"Content-Type": "application/json"}
        
        if method == "POST":
            data = json.dumps(args).encode('utf-8')
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        else:
            req = urllib.request.Request(url, headers=headers, method="GET")
        
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            error_body = e.read().decode('utf-8')
            raise Exception(f"API error {e.code}: {error_body}")
    
    async def _handle_list_resources(self, request_id: Any) -> Dict:
        """List available resources."""
        # Resources could include project/workspace listings
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"resources": []}
        }
    
    async def _handle_read_resource(self, request_id: Any, params: Dict) -> Dict:
        """Read a specific resource."""
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "contents": [{"uri": params.get("uri", ""), "text": ""}]
            }
        }


async def main():
    """Main entry point."""
    import os
    api_url = os.environ.get("UMK_API_URL", "http://127.0.0.1:7000")
    server = MCPServer(api_url)
    await server.start()


if __name__ == "__main__":
    asyncio.run(main())
