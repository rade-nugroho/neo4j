"""Parse immunefi-team/Past-Audit-Competitions (markdown reports) into JSON for load_immunefi.py.

    python3 -I parse_immunefi.py <repo dir> <out.json>

One directory = one competition; every non-README .md = one bug report. The header exists in three
layouts (bold bullets, plain lines, plain bullets), so fields are matched loosely after stripping markdown.
"""
import collections
import datetime
import json
import pathlib
import re
import sys

SEVERITIES = ("Critical", "High", "Medium", "Low", "Insight")
TYPES = {"SC": "Smart Contract", "BC": "Blockchain/DLT", "W&A": "Websites and Applications"}


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*\\<>]", "", s)).strip()


def field(head: str, label: str):
    m = re.search(rf"{label}:\s*(.+)", head, re.I)
    return m.group(1).strip() if m else None


def date(s: str):
    m = re.match(r"(?:\w{3} )?(\w{3})\w* (\d+)\w* (\d{4})", s or "")  # "Jan 29th 2025" or "Thu Jul 25 2024"
    try:
        return datetime.datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%b %d %Y").date().isoformat()
    except (AttributeError, ValueError):
        return None


def report(path: pathlib.Path, slug: str) -> dict:
    text = path.read_text(errors="replace")
    head = "\n".join(clean(l) for l in text[:4000].splitlines())
    first = head.splitlines()[0].lstrip("# ")
    tag = re.search(r"\[\s*([^\]]+?)\s*-\s*(\w+)\s*\]\s*(.*)", first)
    stem = re.match(r"(\d+)-(sc|bc|w-and-a|w-a)?-?(critical|high|medium|low|insight)?-?(.*)", path.stem)
    rid = (re.search(r"\d+", field(head, r"Report ID") or "") or re.search(r"\d{4,}", path.stem)).group(0)
    sev = (field(head, "Report severity") or (tag.group(2) if tag else "") or (stem.group(3) if stem else "") or "").capitalize()
    typ = field(head, "Report type") or (TYPES.get(tag.group(1), tag.group(1)) if tag else None)
    sub = re.search(r"Submitted on (.+?) by @?(\S+) for (?:\[\s*(.+?)\s*\]\((\S+?)\)|(.+))", head)
    impacts = []
    if (m := re.search(r"Impacts:\s*\n(.*?)(?=\n#|\nSubmitted on|\Z)", head, re.S)):  # bullets up to the next heading
        impacts = [l.strip(" -•") for l in m.group(1).splitlines() if 3 < len(l.strip(" -•")) <= 220][:8]
    brief = re.search(r"#+\s*Brief\s*/?\s*Intro\s*\n(.+?)(?=\n#+ |\Z)", text, re.S | re.I) or \
        re.search(r"## Description\s*\n(?:\s*#+ .*\n)*\s*(.+?)(?=\n#+ |\Z)", text, re.S)  # else the first paragraph
    target = field(head, "Target")
    return {"id": rid, "slug": slug, "file": f"{slug}/{path.name}",
            "title": (tag.group(3) if tag and tag.group(3) else stem.group(4).replace("-", " ") if stem else first)[:300],
            "severity": sev if sev in SEVERITIES else None, "type": "Websites and Applications" if typ and typ.startswith("Websites") else typ,
            "target": target.split(" ")[0] if target else None,
            "submitted": date(sub.group(1)) if sub else None, "researcher": sub.group(2).rstrip(".,") if sub else None,
            "competition": (sub.group(3) or sub.group(5)) if sub else None, "competitionUrl": sub.group(4) if sub else None,
            "impacts": impacts, "brief": clean(brief.group(1))[:600] if brief else None}


def main(repo: str, out: str) -> None:
    root = pathlib.Path(repo)
    comps, reports = [], []
    for d in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        rs = [report(p, d.name) for p in sorted(d.rglob("*.md")) if re.search(r"\d{4,}", p.name)]  # report files carry their id
        readme = d / "README.md"
        title = clean(readme.read_text(errors="replace").splitlines()[0].lstrip("# ")) if readme.exists() else None
        name, url = (collections.Counter((r["competition"], r["competitionUrl"]) for r in rs if r["competition"])
                     .most_common(1) or [((None, None), 0)])[0][0]
        dates = sorted(r["submitted"] for r in rs if r["submitted"])
        comps.append({"slug": d.name, "title": title or name or d.name, "immunefiName": name, "url": url,
                      "firstReport": dates[0] if dates else None, "lastReport": dates[-1] if dates else None,
                      "reports": len(rs), **{f"count{s}": sum(r["severity"] == s for r in rs) for s in SEVERITIES}})
        reports += rs
    seen = collections.Counter(r["id"] for r in reports)
    dup = [i for i, n in seen.items() if n > 1]
    for r in reports:  # the same report mirrored twice keeps its id; make the key unique per file
        r["key"] = r["id"] if seen[r["id"]] == 1 else f"{r['id']} ({r['slug']})"
    assert len({r["key"] for r in reports}) == len({(r["id"], r["slug"]) for r in reports})
    reports = list({r["key"]: r for r in reports}.values())
    json.dump({"competitions": comps, "reports": reports}, open(out, "w"), ensure_ascii=False, indent=0)
    miss = {k: sum(not r[k] for r in reports) for k in ("severity", "type", "submitted", "researcher", "target", "impacts", "brief")}
    print(f"{len(comps)} competitions, {len(reports)} reports, {len(dup)} ids in more than one folder; missing fields: {miss}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
