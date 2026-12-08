"""Client for our Mail-Docs MCP server (github.com/vikramragu/Mail-Docs-MCP-Server).

The server runs the Streamable HTTP transport in stateless mode, so each call is
one JSON-RPC POST to /mcp with the bearer token (MCP_AUTH_TOKEN); the reply may
come back as a single server-sent event. The server has no approval step of its
own: this client is only called by an approval that a staff member approved
(architecture.md 8). The server runs with ENABLE_GMAIL_SEND=false and
ALLOWED_DOCUMENT_IDS set to the pulse document.
"""

from __future__ import annotations

import itertools
import json
from typing import Any

import httpx

from desk.clients.base import ProviderNotConfiguredError
from desk.config import Settings, get_settings

_ids = itertools.count(1)


class McpError(RuntimeError):
    pass


class McpClient:
    def __init__(self, settings: Settings | None = None, transport: httpx.BaseTransport | None = None):
        self.s = settings or get_settings()
        if not (self.s.mcp_url and self.s.mcp_auth_token):
            raise ProviderNotConfiguredError("MCP_URL and MCP_AUTH_TOKEN are required")
        self._http = httpx.Client(
            headers={
                "Authorization": f"Bearer {self.s.mcp_auth_token.get_secret_value()}",
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
            timeout=60.0,
            transport=transport,
        )

    def _rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        body = {"jsonrpc": "2.0", "id": next(_ids), "method": method, "params": params or {}}
        r = self._http.post(self.s.mcp_url, json=body)
        if r.status_code != 200:
            raise McpError(f"MCP server returned HTTP {r.status_code}")
        text = r.text
        data_line = next((line for line in text.splitlines() if line.startswith("data:")), None)
        msg = json.loads(data_line[5:].strip() if data_line else text)
        if "error" in msg:
            raise McpError(f"MCP error: {msg['error'].get('message', msg['error'])}")
        return msg["result"]

    def list_tools(self) -> list[str]:
        return [t["name"] for t in self._rpc("tools/list").get("tools", [])]

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Returns the tool's structured result. A tool-level failure (isError) raises McpError."""
        result = self._rpc("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            text = " ".join(c.get("text", "") for c in result.get("content", []) if isinstance(c, dict))
            raise McpError(f"{name} failed: {text[:500]}")
        return result.get("structuredContent") or {"text": result.get("content")}

    def append_to_doc(self, document: str, blocks: list[dict[str, Any]]) -> dict[str, Any]:
        return self.call_tool("docs_append_content", {"document": document, "blocks": blocks, "add_separator": True})

    def create_draft(self, to: list[str], subject: str, body: str) -> dict[str, Any]:
        return self.call_tool("gmail_create_draft", {"to": to, "subject": subject, "body": body, "body_format": "text"})
