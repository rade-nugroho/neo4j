# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=1.2,<2"]
# ///
"""Load the Web3-security sources into the Neo4j memory graph through the neo4j-memory MCP server.

    NEO4J_MCP_TOKEN=... uv run --script load_security.py ackee.json awesome-ethereum-security/README.md

Idempotent: every node is MERGEd on a stable `name`, so re-running updates instead of duplicating.
Sources: Ackee public audit reports (parsed by parse_ackee.py), crytic/awesome-ethereum-security,
the Immunefi Plether case study and five Immunefi severity-standard articles (read 2026-12-12).
"""
import asyncio
import json
import os
import re
import sys

from mcp import ClientSession
from mcp.client.sse import sse_client

URL = os.environ.get("MCP_URL", "https://neo4j-mcp.projectraven.dev/sse")
ACKEE_REPO = "https://github.com/Ackee-Blockchain/public-audit-reports"
AWESOME_REPO = "https://github.com/crytic/awesome-ethereum-security"
PLETHER_URL = "https://immunefi.com/case-studies/plether/"
SEVERITIES = [("Critical", 6), ("High", 5), ("Medium", 4), ("Low", 3), ("Warning", 2), ("Info", 1)]
# old reports have no clean title page: client from the file-name slug
CLIENTS = {"1inch": "1inch", "debridge": "deBridge", "goodghosting": "GoodGhosting", "marinade": "Marinade",
           "axelar": "Axelar", "everstake": "Everstake", "gnosis": "Gnosis", "helio": "Helio", "ipor": "IPOR",
           "kapital": "Kapital DAO", "layer": "LayerZero", "layerzero": "LayerZero", "neon": "Neon EVM",
           "pendle": "Pendle", "reserve": "Reserve", "safe": "Safe", "siren": "Siren", "trader": "Trader Joe",
           "zunami": "Zunami", "astrid": "Astrid Finance", "brahma": "Brahma", "cow": "CoW Protocol",
           "glitter": "Glitter Finance", "looksrare": "LooksRare", "monerium": "Monerium", "ovn": "Overnight (OVN)",
           "solady": "Solady", "candide": "Candide", "catalyst": "Catalyst", "lido": "Lido",
           "rhinestone": "Rhinestone", "sollightning": "SolLightning", "stable": "Stable Labs", "zkemail": "ZK Email"}

STATEMENTS = [
    # constraints for the new labels (existing ontology labels already have theirs)
    *[f"CREATE CONSTRAINT {l.lower()}_name IF NOT EXISTS FOR (n:{l}) REQUIRE n.name IS UNIQUE" for l in
      ["Source", "Organization", "Protocol", "AuditReport", "Finding", "Severity", "Resource", "SecurityTool",
       "AuditCompetition", "Lesson", "Standard", "Rule", "SecurityConcept"]],
    ("UNWIND $sev AS s MERGE (n:Severity {name: s[0]}) SET n.rank = s[1]", "sev"),
    ("""UNWIND $orgs AS o MERGE (n:Organization {name: o.name}) SET n += o""", "orgs"),
    ("""UNWIND $sources AS s MERGE (n:Source {name: s.name}) SET n += s.props
        WITH n, s MATCH (o:Organization {name: s.by}) MERGE (n)-[:PUBLISHED_BY]->(o)""", "sources"),
    ("""UNWIND $tools AS t MERGE (n:SecurityTool {name: t.name}) SET n += t.props
        WITH n, t UNWIND t.by AS by MATCH (o:Organization {name: by}) MERGE (o)-[:MAINTAINS]->(n)""", "tools"),
    # --- Ackee audit reports
    ("""UNWIND $reports AS r
        MERGE (p:Protocol {name: r.client})
        MERGE (a:AuditReport {name: r.name}) SET a += r.props
        MERGE (a)-[:AUDITS]->(p)
        WITH a MATCH (ack:Organization {name: 'Ackee Blockchain Security'}), (src:Source {name: $repo})
        MERGE (a)-[:AUDITED_BY]->(ack) MERGE (a)-[:PUBLISHED_IN]->(src)""", "reports"),
    ("""UNWIND $findings AS f
        MATCH (a:AuditReport {name: f.report}), (s:Severity {name: f.severity})
        MERGE (n:Finding {name: f.name}) SET n += f.props
        MERGE (n)-[:FOUND_IN]->(a) MERGE (n)-[:HAS_SEVERITY]->(s)""", "findings"),
    # --- awesome-ethereum-security
    ("""UNWIND $resources AS r
        MERGE (n:Resource {name: r.name}) SET n += r.props
        WITH n, r MATCH (src:Source {name: $awesome}) MERGE (n)-[l:LISTED_IN]->(src) SET l.section = r.props.section""",
     "resources"),
    ("""UNWIND $listedTools AS t MATCH (n:SecurityTool {name: t.name}), (src:Source {name: $awesome})
        MERGE (n)-[l:LISTED_IN]->(src) SET l.sections = t.sections""", "listedTools"),
    # --- Immunefi severity standards (help-center articles)
    ("""UNWIND $immunefi AS a
        MATCH (imm:Organization {name: 'Immunefi'})
        MERGE (src:Source {name: a.url}) SET src.kind = 'Help article', src.title = a.name, src.url = a.url,
              src.ingested = '2026-12-12'
        MERGE (src)-[:PUBLISHED_BY]->(imm)
        MERGE (st:Standard {name: a.name}) SET st.summary = a.summary, st.url = a.url
        MERGE (st)-[:DEFINED_BY]->(imm) MERGE (st)-[:DESCRIBED_IN]->(src)
        WITH st, a
        CALL (st, a) { UNWIND a.rules AS r
            MERGE (n:Rule {name: r.name}) SET n.text = r.text, n.effect = r.effect, n.why = r.why
            MERGE (n)-[:RULE_OF]->(st) }
        CALL (st, a) { UNWIND a.concepts AS c MERGE (k:SecurityConcept {name: c}) MERGE (st)-[:CONCERNS]->(k) }
        RETURN count(*)""", None),
    ("""UNWIND $immunefi AS a UNWIND a.refs AS ref
        MATCH (x:Standard {name: a.name}), (y:Standard {name: ref}) MERGE (x)-[:REFERENCES]->(y)""", None),
    # --- Immunefi Plether case study
    ("""MATCH (src:Source {name: $plether}), (imm:Organization {name: 'Immunefi'})
        MERGE (p:Protocol {name: 'Plether'}) SET p += $pletherProps
        MERGE (c:AuditCompetition {name: 'Plether audit competition (Immunefi, Nov 2026)'}) SET c += $competition
        MERGE (p)-[:AUDITED_IN]->(c) MERGE (c)-[:HOSTED_BY]->(imm) MERGE (c)-[:DESCRIBED_IN]->(src)
        WITH c, src UNWIND $lessons AS l
        MERGE (n:Lesson {name: l.name}) SET n.text = l.text
        MERGE (n)-[:LEARNED_FROM]->(c) MERGE (n)-[:SOURCE]->(src)""", None),
]


def ackee(reports: list) -> tuple[list, list]:
    out_r, out_f = [], []
    for r in reports:
        new_layout = r["date"] and r["project"] and "Ackee" not in (r["project"] or "")
        client = r["client"] if new_layout else CLIENTS.get(re.split(r"[-.]", r["slug"])[0], r["slug"])
        name = f"Ackee audit: {r['slug']} ({r['year']})"
        counts = r.get("counts") or {}
        sev_counts = {k: counts.get(k) for k in ("critical", "high", "medium", "low", "warning", "info")}
        parsed = len(r["findings"])
        listed = sum(v for v in sev_counts.values() if v) if counts else None
        props = {"slug": r["slug"], "year": r["year"], "date": r["date"], "client": client,
                 "project": r["project"] if new_layout else None,
                 "url": f"{ACKEE_REPO}/blob/master/{r['file']}",
                 "chain": "Solana" if re.search(r"marinade|neon|sollightning|kamino|watt|metadao|zodial|wormhole|spl",
                                                 r["slug"]) else "EVM",
                 "findingsParsed": parsed,
                 # shortcut: findings come from the PDF summary table; some layouts parse partially
                 "findingsComplete": (listed is None and parsed > 0) or listed == parsed,
                 **{f"count{k.title()}": v for k, v in sev_counts.items() if v is not None}}
        out_r.append({"name": name, "client": client, "props": {k: v for k, v in props.items() if v is not None}})
        for f in r["findings"]:
            out_f.append({"name": f"{name} {f['id']}", "report": name, "severity": f["severity"],
                          "props": {k: v for k, v in {"code": f["id"], "title": f["title"],
                                                      "severity": f["severity"], "status": f["status"],
                                                      "client": client, "year": r["year"]}.items() if v}})
    return out_r, out_f


def awesome(readme: str) -> tuple[list, list]:
    resources, tools, section, sub = [], {}, None, None
    for line in readme.splitlines():
        if m := re.match(r"^(##+)\s+(.*)", line):
            depth, title = len(m.group(1)), m.group(2).strip()
            if depth == 2:
                section, sub = title, None
            else:
                sub = title
            continue
        m = re.match(r"^\*\s+\[([^\]]+)\]\(([^)]+)\)\s*(?:-\s*(.*))?$", line) or \
            re.match(r"^\|\s*\[([^\]]+)\]\(([^)]+)\)\s*\|\s*([^|]+)\|\s*(\d{4})", line)
        if not m or section in (None, "Contents", "Contributing"):
            continue
        name, url, desc = m.group(1).strip(), m.group(2).strip(), (m.group(3) or "").strip()
        where = f"{section} / {sub}" if sub else section
        if section == "Tools":
            t = tools.setdefault(name, {"name": name, "props": {"url": url, "description": desc}, "sections": [],
                                        "by": []})
            t["sections"].append(sub)
            if len(desc) > len(t["props"]["description"]):
                t["props"]["description"] = desc
            continue
        props = {"url": url, "section": where, "description": desc or None}
        if m.lastindex == 4:  # conference-talk table row
            props.update(description=None, conference=desc, year=int(m.group(4)))
        resources.append({"name": name, "props": {k: v for k, v in props.items() if v is not None}})
    for t in tools.values():
        t["props"]["category"] = ", ".join(t["sections"])
        if "trailofbits" in t["props"]["url"]:
            t["by"] = ["Trail of Bits"]
    return resources, list(tools.values())


PLETHER = {
    "pletherProps": {"description": "Perpetual futures market on a US dollar index; USDG margin, Pyth prices, "
                                    "shared LP pool with senior and junior tranches",
                     "chain": "Arbitrum One", "mainnetDate": "2026-12-10"},
    "competition": {"start": "2026-11-02", "end": "2026-11-16", "poolUsd": 80000, "nslocInScope": 21400,
                    "researchers": 310, "reports": 1391, "uniqueBugs": 63, "critical": 18, "high": 10,
                    "medium": 11, "low": 24, "insights": 45, "knownIssueReportsClosed": 46,
                    "triageResolvedPct": 84, "escalationAccuracyPct": 93,
                    "rules": ["Runnable proof of concept required for every report",
                              "Issues public in earlier reports or security notes are known issues, no reward",
                              "$20 fee per report in Immunefi credits, refunded for valid reports and duplicates"],
                    "followUp": "Private fix-review audit by two top competition researchers (deltabear, McLovin), "
                                "30 Nov - 6 Dec 2026"},
    "lessons": [
        {"name": "Re-audit code that grew after its last human review",
         "text": "Plether's perps code grew from 9,900 to about 25,200 nSLOC after the pre-audit; about 60% of the code "
                 "had no human review, and the competition found 18 Critical bugs in it."},
        {"name": "Clean AI audits are not evidence of safety",
         "text": "Two AI audits of the near-final Plether code reported no Critical bugs; the audit competition then "
                 "found 18 Critical and 10 High, none in any earlier report."},
        {"name": "Require a runnable PoC in audit competitions",
         "text": "Requiring a working proof of concept for every report, plus excluding known issues and a small "
                 "refundable fee per report, kept 1,391 reports manageable: triage resolved 84% without the team."},
        {"name": "Critical bugs arrive until the end of a competition",
         "text": "Plether's Critical findings: 8 in the first four days, 1 in the next five, 9 in the last six "
                 "(one on the final morning). Do not cut competitions short."},
        {"name": "Review every fix before launch",
         "text": "After the competition, a private audit by two competition researchers reviewed every fix and "
                 "found further Critical and Medium issues, fixed before mainnet."},
    ],
}


ZD = "https://immunefisupport.zendesk.com/hc/en-us/articles/"
# Immunefi severity standards (help-center articles, read 2026-12-12; paraphrased).
# effect: what the rule does to a bug report's severity/payout.
IMMUNEFI = [
    {"name": "Chain Rollbacks", "url": ZD + "16913153448721",
     "summary": "A project's ability to roll back the chain is not a reason to downgrade a bug report's impact, "
                "severity or payout.",
     "concepts": ["Chain rollback", "Primacy of Impact"], "refs": [],
     "rules": [
         {"name": "Rollback ability does not downgrade a report", "effect": "no downgrade",
          "text": "Do not reduce impact, severity or payout because a chain rollback could limit the attack.",
          "why": "Needing a rollback implies a catastrophic bug, which merits the top critical payout; rollbacks may "
                 "fail; and if rollbacks counted, maximum critical rewards would never actually be paid."},
         {"name": "Rollback-capable projects should use flat payouts", "effect": "program design",
          "text": "Projects that can roll back quickly should set flat per-impact rewards, or lower the rewards for the "
                  "impacts they plan to stop with rollbacks, instead of downgrading reports case by case."},
         {"name": "Primacy of Impact is about scope, not impact size", "effect": "clarification",
          "text": "Primacy of Impact makes an in-scope impact on an out-of-scope asset in-scope; it does not change "
                  "how impact is calculated, which ignores feasibility limits like rollbacks."}]},
    {"name": "Pre-Impact Bug Monitoring", "url": ZD + "19430444320401",
     "summary": "How tooling that detects or blocks an exploit before impact affects a report; distinct from the "
                "repeatable-attack standard, and both can apply to one report.",
     "concepts": ["Auto-block tool", "Repeatable attack", "Known issue", "Private mempool"], "refs": [],
     "rules": [
         {"name": "Proven 100% auto-block allows a one-level downgrade", "effect": "downgrade one severity level",
          "text": "If the project objectively proves an automated tool would detect and fully prevent the exploit "
                  "with 100% certainty, the reward may drop one severity level; a reward is still recommended, and "
                  "if the bug is not fixed the project may reasonably not pay.",
          "why": "Variants may evade the tool, the tool has costs, future code may lose the protection, and the bug "
                 "is still there."},
         {"name": "Detection plus human action is case by case", "effect": "case-by-case",
          "text": "Automated detection followed by a human response needs 100% objective proof of detection and of "
                  "prevention; Immunefi weighs who can act alone, how fast and harmless the action is, and the "
                  "time between detection and impact."},
         {"name": "Non-certain detection does not downgrade", "effect": "no downgrade",
          "text": "Detection that is not 100% certain, including humans such as the community, developers or "
                  "validators noticing, is not a valid downgrade reason, unless the project has a history of "
                  "catching that exact transaction type in time."},
         {"name": "Auto-block tooling does not make a bug a known issue", "effect": "clarification",
          "text": "Known issues must be known in detail in advance; the burden of proof is on the project."},
         {"name": "Bypassable detection does not count", "effect": "no downgrade",
          "text": "If Flashbots, a private mempool or similar can bypass the detection tool, it cannot justify a "
                  "downgrade."},
         {"name": "Proof of blocking must be shared", "effect": "requirement",
          "text": "The project must prove the tool catches the specific report and share that proof with the "
                  "whitehat (and Immunefi where needed)."}]},
    {"name": "Attack Investment Amount", "url": ZD + "17243068885265",
     "summary": "When the capital an attack needs (flashloans, own funds, project-controlled assets) can or cannot "
                "justify a downgrade.",
     "concepts": ["Flashloan", "Attack capital", "Griefing"],
     "refs": ["When Is An Impactful Attack Downgraded To Griefing?", "Attacks With A Financial Risk To The Attacker"],
     "rules": [
         {"name": "Flashloan attacks need liquidity now or within 12 months", "effect": "validity condition",
          "text": "Flashloan-based attacks are valid if enough liquidity exists at submission or is expected within "
                  "12 months; higher past or future liquidity does not raise the evaluated impact.",
          "why": "Minimum payouts per severity reward immediate disclosure instead of waiting for impact to grow."},
         {"name": "High required capital is not a downgrade reason", "effect": "no downgrade",
          "text": "Needing a large investment of the attacker's own capital does not downgrade a report (attackers "
                  "have used millions, e.g. the Venus Protocol hack); attacks needing $100M or more are case by case."},
         {"name": "Judge capital by what a blackhat could raise", "effect": "clarification",
          "text": "Evaluation uses what any blackhat could acquire, not the reporting whitehat; capital that could "
                  "be accumulated within 12 months counts."},
         {"name": "Manual emergency actions do not downgrade", "effect": "no downgrade",
          "text": "If stopping an attack that uses a project-controlled asset depends on manually executing an "
                  "emergency action, that is not a valid downgrade reason; Immunefi relies on 12 months of CEX/DEX "
                  "liquidity and the project's history of blocking or seizing capital."}]},
    {"name": "Attacks With A Financial Risk To The Attacker", "url": ZD + "17454897136401",
     "summary": "Financial risk to the attacker justifies a downgrade only when it massively outweighs the reward.",
     "concepts": ["Attack ROI", "Attacker financial risk"], "refs": [],
     "rules": [
         {"name": "Risk must massively outweigh reward to downgrade", "effect": "downgrade only in extreme cases",
          "text": "Low ROI alone, or high risk with high ROI, is not a downgrade reason; blackhat risk tolerance is "
                  "very high (the Nomad Bridge attacker spent $350k in gas on a failed attempt before taking $190M).",
          "why": "Attackers take risks both patiently and recklessly."},
         {"name": "Evaluate risk from an outsider's view", "effect": "clarification",
          "text": "ROI and risk are judged only with information an external user has, not insider knowledge, "
                  "considering what makes the attack fail and how much capital the attacker would lose."}]},
    {"name": "When Is An Impactful Attack Downgraded To Griefing?", "url": ZD + "17455102268305",
     "summary": "High or Critical attacks that never profit the attacker are downgraded to Griefing when the damage "
                "per dollar spent is small.",
     "concepts": ["Griefing", "Denial of service"], "refs": [],
     "rules": [
         {"name": "Damage of $10 or less per $1 spent is Griefing", "effect": "downgrade to Griefing",
          "text": "A non-profitable attack where $1 of cost deals $10 or less of damage is Griefing."},
         {"name": "Damage of $100 or more per $1 spent keeps its severity", "effect": "no downgrade",
          "text": "At $1 cost for $100 or more of damage the attack is motivating enough for a blackhat (e.g. spend "
                  "$1,000 to destroy $100,000)."},
         {"name": "Ratios in between are case by case", "effect": "case-by-case",
          "text": "Between the ratios, or with no direct funds at risk, Immunefi asks whether the attacker could "
                  "profit indirectly and how serious the second-order damage is."},
         {"name": "DoS on an in-scope asset can be Griefing", "effect": "classification",
          "text": "Front-running that makes a user's deposit revert and forces a resubmission damages the user "
                  "without profiting the attacker, which can be classed as Griefing."}]},
]


def params(ackee_json: str, readme_path: str) -> dict:
    reports, findings = ackee(json.load(open(ackee_json)))
    resources, tools = awesome(open(readme_path).read())
    tools += [{"name": "Wake", "props": {"url": "https://github.com/Ackee-Blockchain/wake",
                                         "description": "Python development and testing framework for Solidity "
                                                        "with static analysis and fuzzing; used in Ackee audits",
                                         "category": "Bug finding tools, Testing"}, "sections": [],
               "by": ["Ackee Blockchain Security"]},
              {"name": "Trident", "props": {"url": "https://github.com/Ackee-Blockchain/trident",
                                            "description": "Rust fuzzing and testing framework for Solana programs",
                                            "category": "Bug finding tools, Testing"}, "sections": [],
               "by": ["Ackee Blockchain Security"]}]
    return {
        "sev": SEVERITIES, "repo": ACKEE_REPO, "awesome": AWESOME_REPO, "plether": PLETHER_URL,
        "orgs": [{"name": "Ackee Blockchain Security", "url": "https://ackee.xyz", "kind": "Audit firm"},
                 {"name": "Trail of Bits", "url": "https://www.trailofbits.com", "kind": "Security firm"},
                 {"name": "Immunefi", "url": "https://immunefi.com", "kind": "Bug bounty and audit platform"}],
        "sources": [{"name": ACKEE_REPO, "by": "Ackee Blockchain Security",
                     "props": {"kind": "GitHub repository", "title": "Ackee Blockchain Security public audit reports",
                               "url": ACKEE_REPO, "lastCommit": "2026-07-22", "ingested": "2026-12-12"}},
                    {"name": AWESOME_REPO, "by": "Trail of Bits",
                     "props": {"kind": "GitHub repository", "title": "Awesome Ethereum Security",
                               "url": AWESOME_REPO, "lastCommit": "2020-05-16", "ingested": "2026-12-12",
                               "note": "Curated list last updated 2020: some links and tools are dated"}},
                    {"name": PLETHER_URL, "by": "Immunefi",
                     "props": {"kind": "Case study", "url": PLETHER_URL, "ingested": "2026-12-12",
                               "title": "Plether's audit competition found 18 Critical bugs before mainnet"}}],
        "tools": tools, "reports": reports, "findings": findings, "resources": resources,
        "listedTools": [{"name": t["name"], "sections": t["sections"]} for t in tools if t["sections"]],
        "immunefi": IMMUNEFI,
        **PLETHER,
    }


async def main() -> None:
    token = os.environ.get("NEO4J_MCP_TOKEN") or sys.exit("NEO4J_MCP_TOKEN is not set in this shell.")
    p = params(sys.argv[1], sys.argv[2])
    print(f"{len(p['reports'])} reports, {len(p['findings'])} findings, {len(p['resources'])} resources, "
          f"{len(p['tools'])} tools")
    async with sse_client(URL, headers={"Authorization": f"Bearer {token}"}) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        for st in STATEMENTS:
            query, key = (st, None) if isinstance(st, str) else st
            batches = [p[key][i:i + 200] for i in range(0, len(p[key]), 200)] if key else [None]
            for b in batches:
                args = {k: v for k, v in p.items() if not isinstance(v, list) or k in ("sev", "lessons", "immunefi")}
                if key:
                    args[key] = b
                res = await s.call_tool("write_cypher", {"query": query, "params": args})
                if res.isError:
                    sys.exit(f"FAILED: {res.content[0].text}\n{query[:200]}")
        res = await s.call_tool("read_cypher", {"query":
            "MATCH (n) WHERE n:Source OR n:Organization OR n:Protocol OR n:AuditReport OR n:Finding OR n:Severity "
            "OR n:Resource OR n:SecurityTool OR n:AuditCompetition OR n:Lesson OR n:Standard OR n:Rule "
            "OR n:SecurityConcept "
            "RETURN labels(n)[0] AS label, count(*) AS nodes ORDER BY label"})
        print(res.content[0].text)


if __name__ == "__main__":
    asyncio.run(main())
