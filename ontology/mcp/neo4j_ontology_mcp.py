# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=1.2,<2", "httpx>=0.27"]
# ///
"""MCP server for the Foundry-ontology graph in Neo4j.

Talks to Neo4j's HTTPS Query API (not Bolt), so credentials travel over TLS through
the Traefik route on 443. Configure with env vars:
  DB_URL       default https://neo4j.projectraven.dev
  DB_DATABASE  default neo4j
  DB_USERNAME  default neo4j
  DB_PASSWORD  required
Transport (SSE by default; clients connect to http://MCP_HOST:MCP_PORT/sse):
  MCP_TRANSPORT   sse | stdio (default sse)
  MCP_HOST        default 127.0.0.1
  MCP_PORT        default 8765
"""
import hmac
import os
import re

import httpx
from mcp.server.fastmcp import FastMCP

URL = os.environ.get("DB_URL", "https://neo4j.projectraven.dev").rstrip("/")
DATABASE = os.environ.get("DB_DATABASE", "neo4j")
USERNAME = os.environ.get("DB_USERNAME", "neo4j")
MAX_ROWS = 500  # shortcut: hard cap on returned rows; add paging if callers need more

mcp = FastMCP(
    "neo4j-ontology",
    instructions=(
        "Long-term memory graph in Neo4j. Recall with search, describe and read_cypher before answering; "
        "store new knowledge with write_cypher using MERGE on a stable `name`, link it to existing nodes, "
        "and call get_schema first to reuse existing labels and relationship types."
    ),
    host=os.environ.get("MCP_HOST", "127.0.0.1"),
    port=int(os.environ.get("MCP_PORT", "8765")),
)


class BearerAuth:
    """ASGI wrapper: every HTTP request must carry `Authorization: Bearer <MCP_AUTH_TOKEN>`."""

    def __init__(self, app, token: str):
        self.app, self.expected = app, f"Bearer {token}".encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            got = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(got, self.expected):
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"text/plain")]})
                await send({"type": "http.response.body", "body": b"unauthorized"})
                return
        await self.app(scope, receive, send)


def run(statement: str, parameters: dict | None = None, read_only: bool = True) -> dict:
    """Run one statement via the Query API; return {"rows": [...], ...} or raise with Neo4j's error."""
    password = os.environ.get("DB_PASSWORD")
    if not password:
        raise RuntimeError("DB_PASSWORD is not set in the MCP server's environment.")
    body = {"statement": statement, "parameters": parameters or {}, "includeCounters": True}
    if read_only:
        body["accessMode"] = "Read"  # enforced by Neo4j itself: writes are rejected
    resp = httpx.post(
        f"{URL}/db/{DATABASE}/query/v2",
        json=body,
        auth=(USERNAME, password),
        headers={"Accept": "application/json"},
        timeout=60,
    )
    if resp.status_code == 401:
        raise RuntimeError("Neo4j rejected the credentials (401).")
    payload = resp.json()
    if payload.get("errors"):
        e = payload["errors"][0]
        raise RuntimeError(f"{e.get('code')}: {e.get('message')}")
    data = payload.get("data", {})
    fields, values = data.get("fields", []), data.get("values", [])
    result = {"rows": [dict(zip(fields, v)) for v in values[:MAX_ROWS]]}
    if len(values) > MAX_ROWS:
        result["truncated"] = f"showing {MAX_ROWS} of {len(values)} rows; add LIMIT/SKIP"
    counters = {k: v for k, v in payload.get("counters", {}).items() if v not in (0, False)}
    if counters:
        result["counters"] = counters
    return result


@mcp.tool()
def read_cypher(query: str, params: dict | None = None) -> dict:
    """Run a read-only Cypher query against the ontology graph. Writes are rejected by Neo4j."""
    return run(query, params, read_only=True)


@mcp.tool()
def write_cypher(query: str, params: dict | None = None) -> dict:
    """Run a Cypher query that may create, update or delete data. Prefer MERGE for idempotency."""
    return run(query, params, read_only=False)


@mcp.tool()
def get_schema() -> dict:
    """Labels with node counts, relationship types with counts, and property keys per label."""
    labels = run("MATCH (n) UNWIND labels(n) AS label RETURN label, count(*) AS nodes ORDER BY label")["rows"]
    rels = run("MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS count ORDER BY type")["rows"]
    props = run(
        "MATCH (n) UNWIND labels(n) AS label UNWIND keys(n) AS key "
        "RETURN label, collect(DISTINCT key) AS properties ORDER BY label"
    )["rows"]
    return {"labels": labels, "relationshipTypes": rels, "propertiesByLabel": props}


@mcp.tool()
def describe(name: str) -> dict:
    """Look up ontology elements by exact name (Concept, Principle, AntiPattern, BestPractice, ...)
    with all their properties and direct relationships."""
    return run(
        "MATCH (n {name: $name}) "
        "OPTIONAL MATCH (n)-[r]-(m) "
        "RETURN labels(n) AS labels, properties(n) AS properties, "
        "collect(CASE WHEN r IS NULL THEN null ELSE {direction: CASE WHEN startNode(r) = n THEN 'out' ELSE 'in' END, "
        "type: type(r), relProperties: properties(r), otherLabels: labels(m), otherName: m.name} END) AS relationships",
        {"name": name},
    )


@mcp.tool()
def search(text: str, limit: int = 25) -> dict:
    """Case-insensitive keyword search across every property of every node (list values included).

    A node matches when every word of `text` occurs somewhere in its properties, in any order and in any
    property, so "uninitialized proxy" also finds "uninitialized-proxy". Exact-phrase and name/title hits rank first.
    """
    words = re.findall(r"\w+", text.lower())
    if not words:
        return {"rows": [], "note": "search text has no words"}
    # shortcut: full scan with CONTAINS, fine for tens of thousands of nodes; switch to a full-text index beyond that
    return run(
        "MATCH (n) "
        "WITH n, [k IN keys(n) | [k, CASE WHEN valueType(n[k]) STARTS WITH 'LIST' "
        "  THEN reduce(s = '', v IN n[k] | s + CASE s WHEN '' THEN '' ELSE '; ' END + toString(v)) "
        "  ELSE toString(n[k]) END]] AS props "
        "WHERE all(w IN $words WHERE any(p IN props WHERE toLower(p[1]) CONTAINS w)) "
        "WITH n, [p IN props WHERE any(w IN $words WHERE toLower(p[1]) CONTAINS w)] AS hits, "
        "  toLower(coalesce(toString(n.name), '') + ' ' + coalesce(toString(n.title), '')) AS heading "
        "RETURN labels(n) AS labels, n.name AS name, [p IN hits | p[0]] AS matchedKeys, "
        "  [p IN hits | p[0] + ': ' + left(p[1], 300)] AS matchedText "
        "ORDER BY any(p IN hits WHERE toLower(p[1]) CONTAINS $phrase) DESC, "
        "  size([w IN $words WHERE heading CONTAINS w]) DESC, name LIMIT $limit",
        {"words": words, "phrase": text.lower().strip(), "limit": limit},
    )


if __name__ == "__main__":
    transport = os.environ.get("MCP_TRANSPORT", "sse")
    token = os.environ.get("MCP_AUTH_TOKEN")
    if transport != "sse":
        mcp.run(transport=transport)
    else:
        import uvicorn

        if not token and mcp.settings.host not in ("127.0.0.1", "localhost"):
            raise SystemExit("Refusing to serve SSE on a non-local host without MCP_AUTH_TOKEN.")
        app = mcp.sse_app()
        uvicorn.run(BearerAuth(app, token) if token else app, host=mcp.settings.host, port=mcp.settings.port)
