#!/usr/bin/env python3
"""Turns the findings into one page that the owner of the website can read, print or send on.

    python3 report.py findings.json --out launch-checklist.html
"""
import argparse, html, json, sys
from datetime import datetime
from pathlib import Path

GROUPS = [
    ("stop", "Before launch", "Fix these first. Visitors or Google would notice on the first day."),
    ("soon", "In the first week", "The site can go live with these."),
    ("ask", "Only a person can do this", "Tick them off when they are done."),
    ("fine", "Checked and fine", ""),
]
e = lambda text: html.escape(str(text), quote=True)


def line(f, n):
    answer = "Yes, fixed" if f.get("fixed") else str(f["answer"])
    if len(answer) < 20: answer = answer.replace(" ", "\u00a0")
    box = f'<input type="checkbox" id="done{n}" aria-label="Done: {e(f["title"])}">' if f["level"] != "fine" else ""
    out = f'<li class="{f["level"]}{" fixed" if f.get("fixed") else ""}"><div class="line">{box}<label class="ask"{f" for=done{n}" if box else ""}>{e(f["title"])}</label><i></i><b>{e(answer)}</b></div>'
    if f.get("why"): out += f'<p>{e(f["why"])}</p>'
    if f.get("fix"): out += f'<p class="fix">{e(f["fix"])}</p>'
    where = f.get("where") or []
    if where:
        rows = "".join(f"<li>{e(w)}</li>" for w in where)
        out += f"<ul>{rows}</ul>" if len(where) < 4 else f"<details><summary>Show all {len(where)} places</summary><ul>{rows}</ul></details>"
    return out + "</li>"


def build(data):
    findings = data["findings"] + [{"level": r["level"], "title": r["title"], "answer": r.get("answer", "Look at it"), "why": r.get("why", ""), "fix": r.get("fix", ""), "where": r.get("where", []), "fixed": r.get("fixed")} for r in data.get("read", [])]
    many = {level: [f for f in findings if f["level"] == level] for level, _, _ in GROUPS}
    stops, fixed = len(many["stop"]), sum(bool(f.get("fixed")) for f in findings)
    if stops: verdict = f"Not yet. {stops} {'thing has' if stops == 1 else 'things have'} to be fixed first."
    elif many["ask"]: verdict = "Ready, once a person has done the last step below."
    else: verdict = "Ready to launch."
    day = datetime.fromisoformat(data["checked"]).strftime("%-d %B %Y") if sys.platform != "win32" else datetime.fromisoformat(data["checked"]).strftime("%d %B %Y").lstrip("0")
    n, body = 0, ""
    for level, name, note in GROUPS:
        if not many[level]: continue
        rows = ""
        for f in many[level]:
            n += 1
            rows += line(f, n)
        body += f'<section class="{level}"><h2>{name}</h2>{f"<p>{note}</p>" if note else ""}<ol>{rows}</ol></section>'
    pages = "".join(f"<li>{e(p['title'] or 'No title')}<span>{e(p['url'])}</span></li>" for p in data["pages"])
    more = " There are more, the check stopped there." if data.get("more_pages") else ""
    css = (Path(__file__).resolve().parent.parent / "assets" / "report.css").read_text(encoding="utf-8")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Launch checklist for {e(data['host'])}</title>
<style>{css}</style>
</head>
<body>
<main class="card">
<header><h1>Launch checklist</h1><p class="site">{e(data['host'])}</p><p class="verdict {'no' if stops else 'yes'}">{verdict}{f' {fixed} fixed since the last check.' if fixed else ''}</p><p class="day">Checked on {day}. {len(data['pages'])} pages opened.{more}</p></header>
{body}
<footer><details><summary>Pages that were opened</summary><ul class="pages">{pages}</ul></details><p>The check opens pages the way a visitor does. It never sends a form, never logs in and changes nothing.</p></footer>
</main>
</body>
</html>
"""


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("findings"); p.add_argument("--out", default="launch-checklist.html")
    a = p.parse_args()
    for stream in (sys.stdout, sys.stderr):  # a Windows console cannot show every letter, and that must not end the check
        try: stream.reconfigure(errors="backslashreplace")
        except Exception: pass
    Path(a.out).write_text(build(json.loads(Path(a.findings).read_text(encoding="utf-8"))), encoding="utf-8")
    print(f"Written to {a.out}")
