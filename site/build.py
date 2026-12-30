"""Puts the page, the skill and the sample website into site/dist. python3 site/build.py"""
import base64, json, shutil, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL, DEMO, OUT = ROOT / "skill/website-launch-check", ROOT / "demo-site", ROOT / "site/dist"
sys.path[:0] = [str(SKILL / "scripts"), str(DEMO)]
import check, report, sample

CHOSEN = ["google", "lorem", "price", "heavy"]
b64 = lambda p: base64.b64encode(p.read_bytes()).decode()
parts = lambda folder: {p.relative_to(folder).as_posix(): b64(p) for p in sorted(folder.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}

first = check.result(check.Site(sample.HOME, web=sample.web(CHOSEN)).check())
first["read"] = sample.read(CHOSEN)
full = report.build(first)
wanted = {k: v for k, v in parts(SKILL).items() if k.startswith(("scripts/", "assets/report"))}
data = {"mistakes": sample.MISTAKES, "chosen": CHOSEN, "files": parts(DEMO / "pages"), "skill": wanted, "sample": b64(DEMO / "sample.py"), "last": first, "full": full}
page = (ROOT / "site/page.html").read_text(encoding="utf-8")
page = page.replace("/*REPORT*/", (SKILL / "assets/report.css").read_text(encoding="utf-8"))
page = page.replace("<!--CARD-->", full[full.index("<main"):full.index("</main>") + 7])
page = page.replace("/*DATA*/", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))

OUT.mkdir(exist_ok=True)
(OUT / "index.html").write_text(page, encoding="utf-8")
with zipfile.ZipFile(OUT / "website-launch-check.skill", "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(SKILL.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts: z.write(p, Path(SKILL.name) / p.relative_to(SKILL))
if (ROOT / "docs/cover.jpg").exists(): shutil.copy(ROOT / "docs/cover.jpg", OUT)
print(f"{len(page) / 1000:.0f} kB in {OUT / 'index.html'}")
