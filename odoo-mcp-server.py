#!/usr/bin/env python3
"""
Standalone remote MCP server (Streamable HTTP transport) exposing a
generic Odoo XML-RPC connector. Zero third-party dependencies -- only
the Python standard library -- so it deploys on any plain Python web
host with no pip installs.

Required environment variables:
  ODOO_URL, ODOO_DB, ODOO_USERNAME, ODOO_API_KEY  (your Odoo login)
  AUTH_TOKEN                                       (a secret you pick;
                                                     required as ?token=
                                                     on every request)
  PORT                                             (set automatically by
                                                     most hosts, e.g. Render)
"""
import json
import os
import sys
import xmlrpc.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

SERVER_NAME = "odoo-connector"
SERVER_VERSION = "1.0.0"
PROTOCOL_VERSION = "2025-06-18"

_state = {"uid": None, "models": None}


def _log(msg):
    print(msg, file=sys.stderr, flush=True)


def _env(name):
    val = os.environ.get(name)
    if not val:
        raise RuntimeError(f"Server misconfigured: missing {name}.")
    return val


def _connect():
    if _state["uid"] is not None:
        return
    url = _env("ODOO_URL").rstrip("/")
    db = _env("ODOO_DB")
    username = _env("ODOO_USERNAME")
    api_key = _env("ODOO_API_KEY")

    common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common")
    try:
        uid = common.authenticate(db, username, api_key, {})
    except Exception as e:
        raise RuntimeError(f"Could not reach Odoo at {url}: {e}")

    if not uid:
        raise RuntimeError(
            "Odoo authentication failed. Check ODOO_URL, ODOO_DB, "
            "ODOO_USERNAME, ODOO_API_KEY env vars. If the API key is old "
            "it may have expired."
        )

    _state["uid"] = uid
    _state["models"] = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object")
    _state["db"] = db
    _state["api_key"] = api_key


def _execute_kw(model, method, args, kwargs=None):
    _connect()
    return _state["models"].execute_kw(
        _state["db"], _state["uid"], _state["api_key"],
        model, method, args, kwargs or {}
    )


# ---------------------------------------------------------------------------
# Tool implementations (identical behavior to the local version)
# ---------------------------------------------------------------------------

def tool_odoo_search_read(args):
    model = args["model"]
    domain = args.get("domain") or []
    fields = args.get("fields") or []
    limit = args.get("limit", 100)
    offset = args.get("offset", 0)
    order = args.get("order")
    kwargs = {"fields": fields, "limit": limit, "offset": offset}
    if order:
        kwargs["order"] = order
    return _execute_kw(model, "search_read", [domain], kwargs)


def tool_odoo_read(args):
    model = args["model"]
    ids = args["ids"]
    fields = args.get("fields")
    kwargs = {"fields": fields} if fields else {}
    return _execute_kw(model, "read", [ids], kwargs)


def tool_odoo_search_count(args):
    model = args["model"]
    domain = args.get("domain") or []
    return _execute_kw(model, "search_count", [domain])


def tool_odoo_fields_get(args):
    model = args["model"]
    attrs = args.get("attributes") or ["string", "type", "selection", "required", "relation"]
    return _execute_kw(model, "fields_get", [], {"attributes": attrs})


def tool_odoo_create(args):
    return _execute_kw(args["model"], "create", [args["values"]])


def tool_odoo_write(args):
    return _execute_kw(args["model"], "write", [args["ids"], args["values"]])


def tool_odoo_unlink(args):
    return _execute_kw(args["model"], "unlink", [args["ids"]])


def tool_odoo_call_method(args):
    model = args["model"]
    ids = args.get("ids") or []
    method = args["method"]
    extra_args = args.get("args") or []
    kwargs = args.get("kwargs") or {}
    call_args = [ids] + list(extra_args) if ids else list(extra_args)
    return _execute_kw(model, method, call_args, kwargs)


TOOLS = {
    "odoo_search_read": {
        "fn": tool_odoo_search_read,
        "description": "Read-only. Search and read records from any Odoo model using a domain filter and explicit fields list. Use odoo_search_count first for large result sets.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "domain": {"type": "array", "items": {}},
                "fields": {"type": "array", "items": {"type": "string"}},
                "limit": {"type": "integer", "default": 100},
                "offset": {"type": "integer", "default": 0},
                "order": {"type": "string"}
            },
            "required": ["model"]
        }
    },
    "odoo_read": {
        "fn": tool_odoo_read,
        "description": "Read-only. Read specific records by ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "ids": {"type": "array", "items": {"type": "integer"}},
                "fields": {"type": "array", "items": {"type": "string"}}
            },
            "required": ["model", "ids"]
        }
    },
    "odoo_search_count": {
        "fn": tool_odoo_search_count,
        "description": "Read-only. Count records matching a domain filter.",
        "inputSchema": {
            "type": "object",
            "properties": {"model": {"type": "string"}, "domain": {"type": "array", "items": {}}},
            "required": ["model"]
        }
    },
    "odoo_fields_get": {
        "fn": tool_odoo_fields_get,
        "description": "Read-only. Get field definitions for a model.",
        "inputSchema": {
            "type": "object",
            "properties": {"model": {"type": "string"}, "attributes": {"type": "array", "items": {"type": "string"}}},
            "required": ["model"]
        }
    },
    "odoo_create": {
        "fn": tool_odoo_create,
        "description": "WRITES LIVE DATA. Creates a record. Confirm with the user exactly what will be created before calling.",
        "inputSchema": {
            "type": "object",
            "properties": {"model": {"type": "string"}, "values": {"type": "object"}},
            "required": ["model", "values"]
        }
    },
    "odoo_write": {
        "fn": tool_odoo_write,
        "description": "WRITES LIVE DATA. Updates record(s). Confirm with the user exactly what will change before calling.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "ids": {"type": "array", "items": {"type": "integer"}},
                "values": {"type": "object"}
            },
            "required": ["model", "ids", "values"]
        }
    },
    "odoo_unlink": {
        "fn": tool_odoo_unlink,
        "description": "WRITES LIVE DATA / DESTRUCTIVE. Deletes record(s). Confirm with the user before calling.",
        "inputSchema": {
            "type": "object",
            "properties": {"model": {"type": "string"}, "ids": {"type": "array", "items": {"type": "integer"}}},
            "required": ["model", "ids"]
        }
    },
    "odoo_call_method": {
        "fn": tool_odoo_call_method,
        "description": "Calls an arbitrary method on a model (e.g. workflow actions). May write data -- confirm with the user if the method changes state.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "ids": {"type": "array", "items": {"type": "integer"}},
                "method": {"type": "string"},
                "args": {"type": "array", "items": {}},
                "kwargs": {"type": "object"}
            },
            "required": ["model", "method"]
        }
    },
}


def handle_jsonrpc(msg):
    method = msg.get("method")
    id_ = msg.get("id")
    params = msg.get("params") or {}

    def result(r):
        return {"jsonrpc": "2.0", "id": id_, "result": r}

    def error(code, message):
        return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}

    if method == "initialize":
        return result({
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        })
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return result({})
    if method == "tools/list":
        tools = [{"name": n, "description": s["description"], "inputSchema": s["inputSchema"]} for n, s in TOOLS.items()]
        return result({"tools": tools})
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        spec = TOOLS.get(name)
        if not spec:
            return error(-32602, f"Unknown tool: {name}")
        try:
            output = spec["fn"](arguments)
            return result({"content": [{"type": "text", "text": json.dumps(output, default=str)}], "isError": False})
        except Exception as e:
            return result({"content": [{"type": "text", "text": f"Error: {e}"}], "isError": True})
    if id_ is not None:
        return error(-32601, f"Method not found: {method}")
    return None


class Handler(BaseHTTPRequestHandler):
    def _check_auth(self, query):
        expected = os.environ.get("AUTH_TOKEN")
        if not expected:
            return True  # no token configured -- not recommended, but don't lock the owner out
        token = (query.get("token") or [None])[0]
        auth_header = self.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = token or auth_header[7:]
        return token == expected

    def _send_json(self, status, obj):
        body = json.dumps(obj).encode("utf-8") if obj is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Mcp-Protocol-Version", PROTOCOL_VERSION)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send_json(200, {"status": "ok", "server": SERVER_NAME})
            return
        if parsed.path == "/mcp":
            self.send_response(405)
            self.send_header("Allow", "POST")
            self.end_headers()
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != "/mcp":
            self.send_response(404)
            self.end_headers()
            return

        query = parse_qs(parsed.query)
        if not self._check_auth(query):
            self._send_json(401, {"error": "Unauthorized"})
            return

        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b""
        try:
            msg = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            self._send_json(400, {"error": "Invalid JSON"})
            return

        try:
            response = handle_jsonrpc(msg)
        except Exception as e:
            _log(f"Unhandled error: {e}")
            response = {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32603, "message": str(e)}}

        if response is None:
            # notification -- no body expected
            self.send_response(202)
            self.end_headers()
            return
        self._send_json(200, response)

    def log_message(self, fmt, *args):
        _log(fmt % args)


def main():
    port = int(os.environ.get("PORT", "10000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    _log(f"Odoo MCP server listening on 0.0.0.0:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
