"""The sample website, with or without planted mistakes. The tests and the demo page both use it."""
import json
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

HOME = "https://slackwater-kayaks.example/"
KINDS = {"html": "text/html; charset=utf-8", "css": "text/css", "svg": "image/svg+xml", "png": "image/png", "xml": "application/xml", "txt": "text/plain", "sql": "text/plain"}
HERE = Path(__file__).resolve().parent
MISTAKES = json.loads((HERE / "mistakes.json").read_text(encoding="utf-8"))


def files(chosen=()):
    """Every file of the site as bytes, after the chosen mistakes went in."""
    site = {str(p.relative_to(HERE / "pages")).replace("\\", "/"): p.read_bytes() for p in sorted((HERE / "pages").rglob("*")) if p.is_file()}
    for m in MISTAKES:
        if m["id"] not in chosen: continue
        for edit in m["edits"]:
            for name in [n for n in site if n.endswith(".html")] if edit["in"] == "*" else [edit["in"]]:
                assert edit["find"].encode() in site[name], f"{m['id']} does not fit {name}"
                site[name] = site[name].replace(edit["find"].encode(), edit["put"].encode())
        if "copy" in m: site[m["copy"]["to"]] = site[m["copy"]["from"]] + b"<!--" + b" " * m["copy"]["weigh"] + b"-->"
        site.update({name: text.encode() for name, text in m.get("add", {}).items()})
    return {n: b.replace(b"{{year}}", str(date.today().year).encode()) for n, b in site.items()}


def web(chosen=()):
    """Answers like a web server, for this one domain."""
    site, open_http = files(chosen), any(m.get("open_http") for m in MISTAKES if m["id"] in chosen)

    def ask(url, follow):
        u = urlsplit(url)
        if u.hostname not in ("slackwater-kayaks.example", "www.slackwater-kayaks.example"): return 200, url, {}, b"", 0
        if u.hostname.startswith("www.") or (u.scheme == "http" and not open_http):
            to = HOME.rstrip("/") + (u.path or "/")
            return ask(to, follow) if follow else (301, url, {"location": to}, b"", 0)
        name = u.path.lstrip("/")
        if name == "" or name.endswith("/"): name += "index.html"
        found = name in site
        body = site[name if found else "404.html"]
        return 200 if found else 404, url, {"content-type": KINDS[(name if found else "404.html").rsplit(".", 1)[-1]]}, body, 0.1

    return ask


def read(chosen=(), before=()):
    """What Claude finds when it reads the pages. In the sample these findings are written down beforehand."""
    now = [m["read"] for m in MISTAKES if "read" in m and m["id"] in chosen]
    return now + [{"level": "fine", "title": r["title"], "fixed": True} for r in before if r["level"] != "fine" and r not in now]
