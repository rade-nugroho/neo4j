# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=1.2,<2", "openpyxl>=3.1"]
# ///
"""Load the Audit Root Cause Question Bank (xlsx) into the Neo4j memory graph through the neo4j-memory MCP server.

    NEO4J_MCP_TOKEN=... uv run --script load_question_bank.py "Audit Root Cause Question Bank.xlsx"

Ontology (all MERGEd on `name`, so re-running updates instead of duplicating):
  (:Playbook)<-[:PART_OF]-(:AuditCategory)<-[:IN_CATEGORY]-(:AuditQuestion)-[:EXAMPLE_INCIDENT]->(:Incident)
  (:Playbook)<-[:PART_OF]-(:SeverityCheck)-[:BASED_ON]->(:Standard)   Standard nodes come from load_security.py
Per-audit columns (Status, Bukti) are not stored, except MI-01's filled-in example.
"""
import asyncio
import os
import re
import sys

import openpyxl
from mcp import ClientSession
from mcp.client.sse import sse_client

URL = os.environ.get("MCP_URL", "https://mcp.projectraven.dev/sse")
PLAYBOOK = "Audit Root Cause Question Bank"
# Spellings in the question sheet that name a listed incident differently.
ALIASES = {"euler": "Euler Finance", "harvest": "Harvest Finance", "parity": "Parity Multisig",
           "socket": "Socket/Bungee", "radiant": "Radiant Capital", "onyx": "Onyx Protocol",
           "qubit": "Qubit Finance", "crema": "Crema Finance", "sonne": "Sonne Finance",
           "lido": "Lido deposit frontrun"}


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def rows(ws, width):
    head, *body = ws.iter_rows(values_only=True)
    return [[None if c is None else str(c).strip() for c in r[:width]] for r in body if r[0]]


def parse(path: str) -> dict:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    guide = [r[0] for r in wb["Cara Pakai"].iter_rows(values_only=True)]
    def section(title):  # lines under a heading, up to the next blank row
        start = guide.index(title) + 1
        end = guide.index(None, start) if None in guide[start:] else len(guide)
        return [l.strip() for l in guide[start:end]]
    incidents = [{"name": r[0], "date": r[1], "loss": r[2], "category": r[3], "rootCause": r[4]}
                 for r in rows(wb["Insiden"], 5) if r[1]]  # rows without a date are footnotes
    by_norm = sorted(((norm(i["name"]), i["name"]) for i in incidents), key=lambda x: -len(x[0]))

    def match(mention):
        n = norm(mention)
        hit = next((name for k, name in by_norm if n == k or n.startswith(k + " ")), None)
        return hit or ALIASES.get(n.split(" ")[0] if n else "")

    questions, links = [], []
    for r in rows(wb["Pertanyaan"], 12):
        qid, cat, bug, q, root, signal, verify, impact, examples, prio, _status, evidence = r
        questions.append({"name": qid, "category": cat, "prefix": qid.split("-")[0], "bugClass": bug,
                          "question": q, "rootCause": root, "codeSignals": signal, "verification": verify,
                          "typicalImpact": impact, "examples": None if examples in (None, "-") else examples,
                          "priority": prio, "exampleAnswer": evidence})
        for m in re.split(r";(?![^()]*\))", examples or ""):  # split on ; outside parentheses
            if m.strip() not in ("", "-") and (inc := match(m.strip())):
                links.append({"q": qid, "incident": inc, "mention": m.strip()})
    checks = [{"name": r[0], "title": r[1], "trigger": r[2], "effect": r[3], "threshold": r[4],
               "notADowngradeReason": r[5], "agentQuestion": r[6], "source": r[7]}
              for r in rows(wb["Aturan Severity"], 8) if re.fullmatch(r"SV-\d+", r[0])]
    categories = sorted({(q["prefix"], q["category"]) for q in questions}, key=lambda c: c[1])
    playbook = {"name": PLAYBOOK, "language": "id",
                "priorityLegend": next(l for l in guide if l and "Prioritas:" in l).lstrip("• "),
                "statusValues": ["Belum dicek", "Tidak relevan", "Aman", "Curiga", "Bug terkonfirmasi"],
                "workflow": section("Alur kerja yang disarankan untuk agent"),
                "promptTemplate": "\n".join(section("Template prompt untuk agent")),
                "metaQuestions": [l.lstrip("• ") for l in section("Tiga pertanyaan meta yang mempercepat temuan root cause")]}
    return {"playbook": playbook, "questions": questions, "links": links, "checks": checks, "incidents": incidents,
            "categories": [{"code": c, "name": n, "scope": "Universal" if n.startswith("Universal:") else "Protocol type"}
                           for c, n in categories]}


STATEMENTS = [
    "CREATE CONSTRAINT IF NOT EXISTS FOR (n:Playbook) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (n:AuditCategory) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (n:AuditQuestion) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (n:SeverityCheck) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (n:Incident) REQUIRE n.name IS UNIQUE",
    ("""MERGE (p:Playbook {name: $playbook.name}) SET p += $playbook,
          p.kind = 'Smart-contract audit checklist', p.howToUse = 'Classify the protocol, pick relevant AuditCategory '
          + 'nodes (Universal ones always), answer each AuditQuestion with file:line evidence, P1 first, then run every '
          + 'SeverityCheck before writing the report.'""", None),
    ("""UNWIND $categories AS c MATCH (p:Playbook {name: $playbook.name})
        MERGE (k:AuditCategory {name: c.name}) SET k.code = c.code, k.scope = c.scope
        MERGE (k)-[:PART_OF]->(p)""", None),
    ("""UNWIND $incidents AS i MERGE (n:Incident {name: i.name})
        SET n.date = i.date, n.lossEstimate = i.loss, n.category = i.category, n.rootCause = i.rootCause,
            n.note = 'Loss is a public estimate at the time (USD then); verify before quoting.'""", None),
    ("""UNWIND $questions AS q MATCH (k:AuditCategory {name: q.category})
        MERGE (n:AuditQuestion {name: q.name})
        SET n += q { .bugClass, .question, .rootCause, .codeSignals, .verification, .typicalImpact, .examples,
                     .priority, .exampleAnswer }, n.code = q.name
        MERGE (n)-[:IN_CATEGORY]->(k)""", "questions"),
    ("""UNWIND $links AS l MATCH (q:AuditQuestion {name: l.q}), (i:Incident {name: l.incident})
        MERGE (q)-[r:EXAMPLE_INCIDENT]->(i) SET r.mention = l.mention""", "links"),
    ("""UNWIND $checks AS c MATCH (p:Playbook {name: $playbook.name})
        MERGE (n:SeverityCheck {name: c.name}) SET n += c, n.code = c.name
        MERGE (n)-[:PART_OF]->(p)
        WITH n, c OPTIONAL MATCH (st:Standard) WHERE c.source STARTS WITH st.url
        FOREACH (_ IN CASE WHEN st IS NULL THEN [] ELSE [1] END | MERGE (n)-[:BASED_ON]->(st))""", None),
]


async def main() -> None:
    token = os.environ.get("NEO4J_MCP_TOKEN") or sys.exit("NEO4J_MCP_TOKEN is not set in this shell.")
    p = parse(sys.argv[1])
    print(f"{len(p['questions'])} questions in {len(p['categories'])} categories, {len(p['checks'])} severity checks, "
          f"{len(p['incidents'])} incidents, {len(p['links'])} question-incident links")
    async with sse_client(URL, headers={"Authorization": f"Bearer {token}"}) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        for st in STATEMENTS:
            query, key = (st, None) if isinstance(st, str) else st
            for i in range(0, len(p[key]), 200) if key else [0]:
                args = {k: v for k, v in p.items() if k != key} | ({key: p[key][i:i + 200]} if key else {})
                res = await s.call_tool("write_cypher", {"query": query, "params": args if "$" in query else {}})
                if res.isError:
                    sys.exit(f"FAILED: {res.content[0].text}\n{query[:200]}")
        res = await s.call_tool("read_cypher", {"query":
            "MATCH (n) WHERE n:Playbook OR n:AuditCategory OR n:AuditQuestion OR n:SeverityCheck OR n:Incident "
            "RETURN labels(n)[0] AS label, count(*) AS nodes ORDER BY label UNION ALL "
            "MATCH (:SeverityCheck)-[r:BASED_ON]->(:Standard) RETURN 'BASED_ON links' AS label, count(r) AS nodes"})
        print(res.content[0].text)


if __name__ == "__main__":
    asyncio.run(main())
