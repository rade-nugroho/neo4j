# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=1.2,<2"]
# ///
"""Load Immunefi's past audit competitions (parsed by parse_immunefi.py) into the Neo4j memory graph.

    NEO4J_MCP_TOKEN=... uv run --script load_immunefi.py data/immunefi.json [data/immunefi-writeups.md]

The optional second file is the README of sayan011/Immunefi-bug-bounty-writeups-list (a table of public write-ups):
  (:Writeup)-[:ABOUT]->(:Protocol)   -[:WRITTEN_BY]->(:Researcher)   -[:HAS_SEVERITY]->(:Severity)

  (:BugReport)-[:REPORTED_IN]->(:AuditCompetition)-[:HOSTED_BY]->(:Organization {name:'Immunefi'})
  (:BugReport)-[:HAS_SEVERITY]->(:Severity)   -[:SUBMITTED_BY]->(:Researcher)   -[:HAS_IMPACT]->(:Impact)
Idempotent (MERGE on `name`). Reports keep title, severity, target, impacts and a short intro, not the full text;
`url` points at the full report on GitHub.
"""
import asyncio
import json
import os
import re
import sys

from mcp import ClientSession
from mcp.client.sse import sse_client

URL = os.environ.get("MCP_URL", "https://mcp.projectraven.dev/sse")
REPO = "https://github.com/immunefi-team/Past-Audit-Competitions"
PLETHER = "Plether audit competition (Immunefi, Nov 2026)"  # node created by load_security.py

WRITEUPS_REPO = "https://github.com/sayan011/Immunefi-bug-bounty-writeups-list"
LINK = re.compile(r"\[([^\]]+)\]\((\S+?)\)")


def writeups(readme: str) -> list:
    """Table rows: | bounty | severity | [protocol](write-up link) | [whitehat](profile) |"""
    out = {}
    for line in readme.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 4 or not LINK.search(cells[2]):
            continue
        bounty, sev, proto, who = cells
        hats = [{"name": "@" + n.strip().lstrip("@"), "profile": u} for n, u in LINK.findall(who)]
        for title, url in LINK.findall(proto):
            out[url] = {"url": url, "protocol": title.strip(), "bounty": None if bounty in ("-", "") else bounty,
                        "severityText": None if sev in ("-", "") else sev,
                        "severity": sev.capitalize() if sev.capitalize() in ("Critical", "High", "Medium", "Low") else None,
                        "whitehats": hats}
    return list(out.values())


STATEMENTS = [
    "CREATE CONSTRAINT IF NOT EXISTS FOR (n:BugReport) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (n:Researcher) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (n:Impact) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (n:Writeup) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (n:AuditCompetition) REQUIRE n.name IS UNIQUE",
    "CREATE INDEX IF NOT EXISTS FOR (n:AuditCompetition) ON (n.slug)",
    ("""MERGE (s:Severity {name: 'Insight'}) ON CREATE SET s.rank = 1
        MERGE (o:Organization {name: 'Immunefi'})
        MERGE (src:Source {name: $repo}) SET src.kind = 'GitHub repository', src.url = $repo,
              src.title = 'Immunefi past audit competitions (mirror of reports.immunefi.com)'
        MERGE (src)-[:PUBLISHED_BY]->(o)""", None),
    ("""UNWIND $competitions AS c
        MATCH (o:Organization {name: 'Immunefi'}), (src:Source {name: $repo})
        MERGE (k:AuditCompetition {name: c.name})
        SET k += c { .slug, .title, .immunefiName, .url, .firstReport, .lastReport, .reports, .countCritical,
                     .countHigh, .countMedium, .countLow, .countInsight },
            k.reportsUrl = $repo + '/tree/main/' + c.slug
        MERGE (k)-[:HOSTED_BY]->(o) MERGE (k)-[:PUBLISHED_IN]->(src)""", "competitions"),
    ("""UNWIND $reports AS r
        MATCH (k:AuditCompetition {slug: r.slug}), (s:Severity {name: r.severity})
        MERGE (b:BugReport {name: 'Immunefi #' + r.key})
        SET b += r { .id, .title, .severity, .type, .target, .submitted, .brief }, b.url = $repo + '/blob/main/' + r.file
        MERGE (b)-[:REPORTED_IN]->(k) MERGE (b)-[:HAS_SEVERITY]->(s)
        FOREACH (h IN CASE WHEN r.researcher IS NULL THEN [] ELSE [r.researcher] END |
            MERGE (p:Researcher {name: '@' + h}) MERGE (b)-[:SUBMITTED_BY]->(p))
        FOREACH (i IN r.impacts | MERGE (m:Impact {name: i}) MERGE (b)-[:HAS_IMPACT]->(m))""", "reports"),
    ("""MERGE (src:Source {name: $writeupsRepo}) SET src.kind = 'GitHub repository', src.url = $writeupsRepo,
              src.title = 'Immunefi bug bounty write-ups list (community-maintained, includes other platforms)'
        WITH src UNWIND $writeups AS x
        MERGE (w:Writeup {name: x.url})
        SET w += x { .url, .bounty, .severityText }, w.title = x.protocol + ' bug bounty write-up'
        MERGE (w)-[:LISTED_IN]->(src)
        MERGE (p:Protocol {name: x.protocol}) MERGE (w)-[:ABOUT]->(p)
        FOREACH (h IN x.whitehats | MERGE (r:Researcher {name: h.name}) SET r.profile = h.profile
            MERGE (w)-[:WRITTEN_BY]->(r))
        WITH w, x MATCH (s:Severity {name: x.severity}) MERGE (w)-[:HAS_SEVERITY]->(s)""", "writeups"),
]


async def main() -> None:
    token = os.environ.get("NEO4J_MCP_TOKEN") or sys.exit("NEO4J_MCP_TOKEN is not set in this shell.")
    p = json.load(open(sys.argv[1]))
    for c in p["competitions"]:
        c["name"] = PLETHER if c["slug"] == "plether" else f"Immunefi competition: {c['title']}"
    assert len({c["name"] for c in p["competitions"]}) == len(p["competitions"])
    p["writeups"] = writeups(open(sys.argv[2]).read()) if len(sys.argv) > 2 else []
    print(f"{len(p['competitions'])} competitions, {len(p['reports'])} reports, {len(p['writeups'])} write-ups")
    async with sse_client(URL, headers={"Authorization": f"Bearer {token}"}) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        for st in STATEMENTS:
            query, key = (st, None) if isinstance(st, str) else st
            for i in range(0, len(p[key]), 200) if key else [0]:
                args = {"repo": REPO, "writeupsRepo": WRITEUPS_REPO} | ({key: p[key][i:i + 200]} if key else {})
                res = await s.call_tool("write_cypher", {"query": query, "params": args if "$" in query else {}})
                if res.isError:
                    sys.exit(f"FAILED: {res.content[0].text}\n{query[:200]}")
        res = await s.call_tool("read_cypher", {"query":
            "MATCH (n) WHERE n:AuditCompetition OR n:BugReport OR n:Researcher OR n:Impact OR n:Writeup "
            "RETURN labels(n)[0] AS label, count(*) AS nodes ORDER BY label"})
        print(res.content[0].text)


if __name__ == "__main__":
    asyncio.run(main())
