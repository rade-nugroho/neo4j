"""Parse Ackee Blockchain public audit PDFs into JSON (report metadata, severity counts, findings).
    python3 -I parse_ackee.py <public-audit-reports dir> <out.json>
Needs `pdftotext` (poppler). Reports whose layout the parser does not recognise keep metadata only.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

SEV = ["Critical", "High", "Medium", "Low", "Warning", "Info"]
ROW = re.compile(r"^\s+([CHMLWI]\d+):\s*(.*)$")
SEV_OF = dict(zip("CHMLWI", SEV))
CONT = re.compile(r"^\s{1,4}(\S.*?)\s*$")


def text(pdf: Path) -> str:
    return subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True).stdout


def parse(pdf: Path) -> dict:
    t = text(pdf)
    lines = t.splitlines()
    head = [l.strip() for l in lines[:12] if l.strip()]
    slug = pdf.stem.removeprefix("ackee-blockchain-").removesuffix("-report")
    rep = {"file": f"{pdf.parent.name}/{pdf.name}", "year": int(pdf.parent.name), "slug": slug,
           "client": head[1] if len(head) > 1 else None, "project": head[2] if len(head) > 2 else None,
           "date": next((h for h in head if re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}", h)), None)}
    # severity counts: header row "Critical High Medium Low Warning Info Total" then a row of ints
    for i, l in enumerate(lines):
        if re.search(r"Critical\s+High\s+Medium\s+Low", l):
            nums = next((re.findall(r"\d+", n) for n in lines[i + 1:i + 4] if re.fullmatch(r"[\s\d]+", n) and n.strip()), None)
            hdr = re.findall(r"Critical|High|Medium|Low|Warning|Info|Total", l)
            if nums and len(nums) == len(hdr):
                rep["counts"] = {h.lower(): int(n) for h, n in zip(hdr, nums)}
                break
    # findings table: indented rows "M1: title ...", title may wrap; severity comes from the ID prefix,
    # which every report generation uses (column layouts differ between years)
    findings, cur = {}, None
    starts = [i for i, l in enumerate(lines)
              if re.search(r"Findings in detail|Summary of [Ff]indings|Findings Summary|Table of Findings", l)
              and not re.search(r"\. \. \.|Go back", l)]
    for i in starts:
        for l in lines[i + 1:i + 400]:
            if re.match(r"^[CHMLWI]\d+:", l) or re.match(r"^\s*(Report Revision|Appendix)", l):
                break  # column-0 ID = detailed finding heading: the table is over
            if m := ROW.match(l):
                fid, title = m.group(1), re.split(r"\s{2,}", m.group(2).strip())[0]
                st = re.search(r"(Fixed|Acknowledged|Reported|Partially fixed|Not fixed|Invalidated)\s*$", l)
                if fid in findings:  # same finding repeated in a later revision's table: keep the first
                    if st:
                        findings[fid]["status"] = st.group(1)  # later revision has the newer status
                    cur = None
                    continue
                cur = findings[fid] = {"id": fid, "title": title, "severity": SEV_OF[fid[0]],
                                       "status": st.group(1) if st else None}
            elif cur and (c := CONT.match(l)) and not re.search(r"Ackee|of \d+$|Finding title|Severity|Table \d", l):
                cur["title"] = (cur["title"] + " " + re.split(r"\s{2,}", c.group(1))[0]).strip()
            else:
                cur = None
    rep["findings"] = list(findings.values())
    return rep


if __name__ == "__main__":
    root, out = Path(sys.argv[1]), Path(sys.argv[2])
    reports = [parse(p) for p in sorted(root.glob("20*/*.pdf"))]
    out.write_text(json.dumps(reports, indent=1, ensure_ascii=False))
    ok = sum(1 for r in reports if r["findings"])
    print(f"{len(reports)} reports, {ok} with findings, {sum(len(r['findings']) for r in reports)} findings,"
          f" {sum(1 for r in reports if 'counts' in r)} with counts")
    # self-check: where both exist, parsed findings per severity should match the summary counts
    bad = [r["slug"] for r in reports if r.get("counts") and r["findings"] and
           sum(r["counts"].get(s.lower(), 0) for s in SEV) != len(r["findings"])]
    print("count mismatches:", len(bad), bad[:15])
