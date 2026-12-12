# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=1.2,<2", "httpx>=0.27"]
# ///
"""End-to-end check over real MCP SSE (starts the server on MCP_PORT, default 18765). Point DB_URL/DB_PASSWORD at a THROWAWAY database:
it loads ../foundry-ontology.cypher through write_cypher and creates/deletes a probe node.
    DB_URL=http://localhost:17474 DB_PASSWORD=... uv run --script test_server.py
"""
import asyncio
import json
import subprocess
import time
import os
import re
import sys
from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.sse import sse_client

HERE = Path(__file__).parent


async def main() -> None:
    port = os.environ.setdefault("MCP_PORT", "18765")
    os.environ["MCP_TRANSPORT"] = "sse"
    os.environ["MCP_AUTH_TOKEN"] = "test-token"
    proc = subprocess.Popen(["uv", "run", "--quiet", "--script", str(HERE / "neo4j_ontology_mcp.py")], env=dict(os.environ))
    try:
        await checks(f"http://127.0.0.1:{port}/sse")
    finally:
        proc.terminate()


async def checks(url: str) -> None:
    auth = {"Authorization": "Bearer test-token"}
    for _ in range(120):  # wait for the server to listen
        try:
            async with httpx.AsyncClient() as c:
                r = await c.get(url, headers={"Authorization": "Bearer wrong"}, timeout=2)
                break
        except httpx.HTTPError:
            time.sleep(0.5)
    assert r.status_code == 401, r.status_code  # wrong token is refused
    async with httpx.AsyncClient() as c:
        assert (await c.post(url.replace("/sse", "/messages/"), timeout=2)).status_code == 401  # no token
    async with sse_client(url, headers=auth) as (r, w), ClientSession(r, w) as s:
        await s.initialize()

        async def call(tool, **args):
            res = await s.call_tool(tool, args)
            text = res.content[0].text if res.content else ""
            return res.isError, (json.loads(text) if not res.isError else text)

        tools = {t.name for t in (await s.list_tools()).tools}
        assert tools == {"read_cypher", "write_cypher", "get_schema", "describe", "search"}, tools

        script = (HERE.parent / "foundry-ontology.cypher").read_text()
        statements = [st for st in re.split(r";\s*\n", script) if st.strip() and not all(
            l.strip().startswith("//") or not l.strip() for l in st.splitlines())]
        for st in statements:
            err, out = await call("write_cypher", query=st)
            assert not err, f"load failed: {out}\n{st[:200]}"

        _, schema = await call("get_schema")
        counts = {row["label"]: row["nodes"] for row in schema["labels"]}
        assert counts == {"AntiPattern": 8, "BestPractice": 44, "Concept": 26, "DatasetConcept": 5, "Guideline": 9,
                          "Principle": 4, "StructuralTopic": 6, "Tool": 6, "Tradeoff": 4}, counts
        assert sum(r["count"] for r in schema["relationshipTypes"]) == 202, schema["relationshipTypes"]

        _, god = await call("describe", name="The God Object")
        row = god["rows"][0]
        assert row["labels"] == ["AntiPattern"] and len(row["properties"]["indicators"]) == 4, row
        assert {"VIOLATES", "CONCERNS", "PREVENTS", "RELATED_TO"} <= {x["type"] for x in row["relationships"]}

        _, hits = await call("search", text="NULL")  # case-insensitive, matches the God Object indicator
        assert "The God Object" in [h["name"] for h in hits["rows"]], hits
        _, hits = await call("search", text="object, GOD")  # every word, any order, punctuation ignored
        assert hits["rows"][0]["name"] == "The God Object", hits
        _, hits = await call("search", text="god zzznotthere")  # all words must match
        assert hits["rows"] == [], hits

        _, none = await call("describe", name="does-not-exist")
        assert none["rows"] == [], none

        err, msg = await call("read_cypher", query="CREATE (:Probe)")
        assert err and "AccessMode" in msg, msg  # read tool cannot write

        err, msg = await call("read_cypher", query="RETURN nope")
        assert err and "SyntaxError" in msg, msg

        _, made = await call("write_cypher", query="CREATE (p:Probe {v: $v}) RETURN p.v AS v", params={"v": 7})
        assert made["rows"] == [{"v": 7}] and made["counters"]["nodesCreated"] == 1, made
        _, gone = await call("write_cypher", query="MATCH (p:Probe) DELETE p")
        assert gone["counters"]["nodesDeleted"] == 1, gone

        _, rerun = await call("write_cypher", query=statements[-2])  # idempotent re-run creates nothing
        assert "nodesCreated" not in rerun.get("counters", {}), rerun
    print(f"OK: {len(statements)} statements loaded, all tool checks passed")


if __name__ == "__main__":
    asyncio.run(main())
    sys.exit(0)
