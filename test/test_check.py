"""python3 -m unittest discover -s test"""
import json, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "skill/website-launch-check/scripts"), str(ROOT / "demo-site")]
import check, report, sample


def run(*chosen, before=None):
    data = check.result(check.Site(sample.HOME, web=sample.web(chosen)).check(), before)
    data["read"] = sample.read(chosen, before["read"] if before else ())
    return data


bad = lambda data: {f["id"] for f in data["findings"] if f["level"] in ("stop", "soon")}


class Sample(unittest.TestCase):
    def test_the_finished_site_passes(self):
        data = run()
        self.assertEqual(bad(data), set())
        self.assertEqual(len(data["pages"]), 5)
        self.assertEqual([f["id"] for f in data["findings"] if f["level"] == "ask"], ["forms"])

    def test_every_planted_mistake_is_found_and_nothing_else(self):
        for m in sample.MISTAKES:
            with self.subTest(m["label"]): self.assertEqual(bad(run(m["id"])), {m["finds"]} - {""})

    def test_all_mistakes_together(self):
        self.assertEqual(bad(run(*[m["id"] for m in sample.MISTAKES])), {m["finds"] for m in sample.MISTAKES} - {""})

    def test_second_check_says_what_was_fixed(self):
        first = run("dead", "google", "price")
        second = run("google", before=first)
        self.assertEqual([f["id"] for f in second["findings"] if f.get("fixed")], ["dead"])
        self.assertIn("2 fixed since the last check", report.build(second))

    def test_the_report(self):
        page = report.build(run("google", "price"))
        self.assertIn("Not yet. 2 things have to be fixed first.", page)
        self.assertIn("The same course costs the same everywhere", page)
        self.assertIn("Ready, once a person has done the last step below.", report.build(run()))
        evil = {**run(), "read": [{"level": "stop", "title": "<script>alert(1)</script>"}]}
        self.assertNotIn("<script>", report.build(evil))


class RealServer(unittest.TestCase):
    """The same script over a real connection, the way Claude runs it."""

    def test_command(self):
        site = sample.files(["dead", "alt"])

        class Answer(BaseHTTPRequestHandler):
            asked = []

            def do_GET(self):
                Answer.asked.append((self.command, self.path))
                name = self.path.lstrip("/")
                if name == "" or name.endswith("/"): name += "index.html"
                body = site.get(name, site["404.html"]).replace(sample.HOME.encode(), f"http://127.0.0.1:{port}/".encode())
                self.send_response(200 if name in site else 404)
                self.send_header("Content-Type", sample.KINDS.get(name.rsplit(".", 1)[-1], sample.KINDS["html"]) if name in site else sample.KINDS["html"])
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_POST = do_GET

            def log_message(self, *a): pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Answer)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as d:
            scripts = ROOT / "skill/website-launch-check/scripts"
            subprocess.run([sys.executable, scripts / "check.py", f"http://127.0.0.1:{port}", "--out", f"{d}/f.json"], check=True, capture_output=True)
            subprocess.run([sys.executable, scripts / "report.py", f"{d}/f.json", "--out", f"{d}/r.html"], check=True, capture_output=True)
            data = json.loads(Path(d, "f.json").read_text(encoding="utf-8"))
            self.assertIn("127.0.0.1", Path(d, "r.html").read_text(encoding="utf-8"))
        server.shutdown(); server.server_close()
        self.assertEqual(len(data["pages"]), 5)
        self.assertLessEqual({"dead", "alt"}, bad(data))
        self.assertIn("address", {f["id"] for f in data["findings"] if f["level"] == "ask"})
        self.assertEqual({m for m, _ in Answer.asked}, {"GET"}, "the check may only read")


if __name__ == "__main__":
    unittest.main()
