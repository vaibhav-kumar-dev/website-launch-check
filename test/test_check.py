"""python3 -m unittest discover -s test"""
import json, random, subprocess, sys, tempfile, threading, unittest
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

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


HTML = "text/html; charset=utf-8"


def html(title, extra="", tag='<script>gtag("config", "G-ABC1234567")</script>', h1=None):
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>'
            f'<meta name="description" content="{title} at Brightwater."><link rel="icon" href="/icon.svg"><meta property="og:title" content="{title}"><meta property="og:image" content="/share.png"></head>'
            f'<body><h1>{h1 or title}</h1><p>{"Boats, paddles and a calm river. " * 12}</p>{extra}<a href="/">Home</a> <a href="/about/">About</a> <a href="/privacy/">Privacy</a>'
            f'<footer>© {date.today().year} Brightwater</footer>{tag}</body></html>')


def small(extra="", **more):
    """A finished little website. Every test adds one thing to it."""
    return {"/": html("Brightwater", extra, **more), "/about/": html("About us", **more), "/privacy/": html("Privacy", **more),
            "/icon.svg": (200, "image/svg+xml", b"<svg/>"), "/share.png": (200, "image/png", b"png"),
            "/robots.txt": (200, "text/plain", b"User-agent: *\nAllow: /\n"), "/sitemap.xml": (200, "application/xml", b"<urlset><url><loc>https://www.brightwater.example/</loc></url></urlset>")}


def fake(pages, home="https://www.brightwater.example", others=None, redirects=True, loose=(), asked=None):
    """Answers like the web, for a site on host names that look real. A page is HTML, or (status, kind, body)."""
    host = urlsplit(home).hostname

    def ask(url, follow):
        if asked is not None: asked.append(url)
        try: u = urlsplit(url)
        except ValueError: return 0, url, {"error": "nobody can read this address"}, b"", 0.1
        for name, status in (others or {}).items():
            if (u.hostname or "").endswith(name): return status, url, {}, b"", 0.1
        if (u.hostname or "").removeprefix("www.") != host.removeprefix("www."): return 200, url, {}, b"", 0.1
        if redirects and (u.hostname != host or u.scheme != "https"):
            to = home + (u.path or "/") + ("?" + u.query if u.query else "")
            return ask(to, follow) if follow else (301, url, {"location": to}, b"", 0.1)
        path = u.path or "/"
        got = pages.get(path + ("?" + u.query if u.query else ""), pages.get(path) if path in loose else None)
        if got is None: return 404, url, {"content-type": HTML}, b"<title>Not found</title><h1>Not found</h1>", 0.1
        if isinstance(got, tuple): return got[0], url, {"content-type": got[1]}, got[2], 0.1
        return 200, url, {"content-type": HTML}, got.encode(), 0.1

    return ask


def look(pages, start="https://www.brightwater.example/", **more):
    return check.result(check.Site(start, web=fake(pages, **more)).check())


one = lambda data, id: [f for f in data["findings"] if f["id"] == id][0]


class RealWorld(unittest.TestCase):
    """What real websites throw at the check. Each of these once gave a wrong answer or ended the check."""

    def test_the_small_site_is_clean(self):
        data = look(small())
        self.assertEqual(bad(data), set())
        self.assertEqual(len(data["pages"]), 3)

    def test_big_sites_that_turn_checks_away_are_not_dead_links(self):
        links = '<a href="https://www.linkedin.com/company/brightwater">LinkedIn</a> <a href="https://busy.example/">A busy shop</a> <a href="https://gone.example/page">A page that is gone</a>'
        dead = one(look(small(links), others={"linkedin.com": 999, "busy.example": 503, "gone.example": 404}), "dead")
        self.assertEqual(len(dead["where"]), 1)
        self.assertIn("gone.example", dead["where"][0])

    def test_a_server_error_on_the_own_site_is_a_dead_link(self):
        pages = small('<a href="/shop/">Shop</a>'); pages["/shop/"] = (500, HTML, b"<h1>Error</h1>")
        self.assertIn("dead", bad(look(pages)))

    def test_typed_without_www(self):
        self.assertEqual(bad(look(small(), start="brightwater.example")), set())
        two = one(look(small(), redirects=False), "www")
        self.assertEqual((two["answer"], two["fix"]), ("Two sites", "Redirect brightwater.example to www.brightwater.example."))

    def test_one_page_under_many_queries_counts_once(self):
        times = "".join(f'<a href="/book/?t={t}">{t}</a> ' for t in ("checkup", "hygiene", "kids", "filling", "implant", "whitening", "aligners", "emergency", "braces", "crown", "night"))
        pages = small('<a href="/book/">Book</a>'); pages["/book/"] = html("Book a time", times)
        data = look(pages, loose=("/book/",))
        self.assertEqual(bad(data), set())
        self.assertEqual([p["url"].split("example")[1] for p in data["pages"]], ["/", "/book/", "/about/", "/privacy/"])

    def test_pages_that_differ_by_query_are_all_read(self):
        posts = {f"/?p={n}": html(f"Post {n}") for n in range(1, 7)}
        pages = {**small("".join(f'<a href="/?p={n}">Post {n}</a> ' for n in range(1, 7))), **posts}
        self.assertEqual(len(look(pages)["pages"]), 9)

    def test_links_that_do_something_are_never_opened(self):
        asked = []
        shop = '<a href="/shop/?add-to-cart=7">Add to basket</a> <a href="/account/?action=logout">Log out</a> <a href="/wp-login.php?action=logout&_wpnonce=abc">Log out</a> <a href="/logout/">Leave</a>'
        look(small(shop), asked=asked)
        self.assertEqual([u for u in asked if "add-to-cart" in u or "logout" in u], [])

    def test_an_icon_title_is_not_the_page_title(self):
        icon = '<a href="/about/"><svg viewBox="0 0 9 9"><title>Facebook</title><path d="M0 0"/></svg></a>'
        pages = small(); pages["/"] = html("Brightwater", icon, h1='<svg viewBox="0 0 9 9"><title>Logo</title></svg> Brightwater')
        data = look(pages)
        self.assertEqual(data["pages"][0]["title"], "Brightwater")
        self.assertEqual(bad(data), set(), "the icon link has a name, and the headline is still read")

    def test_a_counting_pixel_is_no_picture(self):
        asked = []
        pixel = '<noscript><img height="1" width="1" style="display:none" src="https://www.facebook.com/tr?id=1&ev=PageView&noscript=1"></noscript><img src="/px.gif" width="1" height="1">'
        self.assertEqual(bad(look(small(pixel), asked=asked)), set())
        self.assertEqual([u for u in asked if "facebook" in u or "px.gif" in u], [])

    def test_other_visit_counters_count_too(self):
        plausible = '<script defer data-domain="brightwater.example" src="https://plausible.io/js/script.js"></script>'
        counting = lambda data: (one(data, "counting")["level"], one(data, "counting")["answer"])
        self.assertEqual(counting(look(small(tag=plausible))), ("fine", "Plausible"))
        pages = small(tag=plausible); pages["/about/"] = html("About us", tag="")
        self.assertEqual(counting(look(pages)), ("soon", "1 page is not"))
        self.assertEqual(counting(look(small(tag=""))), ("soon", "No"))

    def test_a_firewall_is_not_a_dead_website(self):
        data = check.result(check.Site("https://www.brightwater.example/", web=lambda url, follow: (403, url, {"content-type": HTML}, b"<title>Just a moment...</title>", 0.1)).check())
        self.assertEqual([(f["id"], f["level"], f["title"]) for f in data["findings"]], [("opens", "stop", "This check can read the website")])
        self.assertIn("firewall", data["findings"][0]["why"])

    def test_a_site_in_a_folder_stays_in_its_folder(self):
        pages = {"/shop/": html("Shop", '<a href="/shop/tea/">Tea</a> <a href="/blog/">A blog next door</a>'), "/shop/tea/": html("Tea"), "/blog/": html("Blog"), "/": html("Home"), "/about/": html("About us"), "/privacy/": html("Privacy")}
        data = look(pages, start="https://www.brightwater.example/shop/")
        self.assertEqual([p["url"].split("example")[1] for p in data["pages"]], ["/shop/", "/shop/tea/"])

    def test_garbage_never_ends_the_check(self):
        rnd = random.Random(11)
        bits = ['<a href="', '<img src="', '<link rel="canonical" href="', '<form action="', '<iframe src="', "http://[", "https://[::1", "//", "http://h:port/", "%", "%zz", " ", "\t", "\n", "ü", "日本", "?", "#", "&", "=", "mailto:", "tel:", "javascript:", '">', "</a>", "<svg>", "<title>", "</title>", "<noscript>", "<h1>", "<![CDATA[", "<!--", "\x00", "x" * 50, "../", "@", ":", "[", "]", "<meta name=robots content=", "<script>", "</script>", "<base href='"]
        for n in range(300):
            page = html("Brightwater", "".join(rnd.choice(bits) for _ in range(rnd.randint(1, 30))))
            pages = small(); pages["/"] = page
            try: report.build(look(pages))
            except Exception as e: self.fail(f"round {n}: {type(e).__name__}: {e}\n{page[-400:]}")


class CarelessAddresses(unittest.TestCase):
    """Addresses the way people type them, over a real connection: with spaces, umlauts and other alphabets."""

    def test_command(self):
        extra = ('<a href="/files/price list.pdf">Prices</a> <a href="/über-uns/">Über uns</a> <a href="/find?place=12 High Street, Leeds">Map</a> '
                 '<img src="/pictures/team photo.jpg" alt="The team"> <img src="/pictures/camera.jpg" alt="The river"> <img src="/pictures/写真.jpg">')
        site = {"/": html("Brightwater", extra), "/about/": html("About us"), "/privacy/": html("Privacy"), "/über-uns/": html("Über uns"), "/find": html("Find us"), "/files/price list.pdf": b"%PDF-1.4",
                "/pictures/team photo.jpg": b"jpg", "/pictures/写真.jpg": b"jpg", "/pictures/camera.jpg": b"0" * 8_000_000, "/icon.svg": b"<svg/>", "/share.png": b"png"}

        class Answer(BaseHTTPRequestHandler):
            def do_GET(self):
                got = site.get(unquote(urlsplit(self.path).path))
                body = b"<title>Not found</title><h1>Not found</h1>" if got is None else got.encode() if isinstance(got, str) else got
                self.send_response(404 if got is None else 200)
                self.send_header("Content-Type", HTML if got is None or isinstance(got, str) else "application/octet-stream")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try: self.wfile.write(body)
                except OSError: pass  # the check stops reading a big file after 3 MB

            def log_message(self, *a): pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Answer)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as d:
            scripts = ROOT / "skill/website-launch-check/scripts"
            ran = subprocess.run([sys.executable, scripts / "check.py", f"http://127.0.0.1:{server.server_address[1]}", "--out", f"{d}/f.json"], capture_output=True)
            self.assertEqual(ran.returncode, 0, ran.stderr.decode("utf-8", "replace")[-800:])
            subprocess.run([sys.executable, scripts / "report.py", f"{d}/f.json", "--out", f"{d}/r.html"], check=True, capture_output=True)
            data = json.loads(Path(d, "f.json").read_text(encoding="utf-8"))
        server.shutdown(); server.server_close()
        self.assertNotIn("dead", bad(data))
        self.assertIn("Über uns", [p["title"] for p in data["pages"]])
        self.assertIn("(8.0 MB)", one(data, "pictures")["where"][0])
        self.assertIn("写真.jpg", one(data, "alt")["where"][0])


class Corners(unittest.TestCase):
    """Small things that no other test reaches."""

    def test_an_address_goes_over_the_wire_the_way_a_browser_sends_it(self):
        self.assertEqual(check.sendable("https://bücher.example/über uns/?q=tee & kaffee"), "https://xn--bcher-kva.example/%C3%BCber%20uns/?q=tee%20&%20kaffee")
        self.assertEqual(check.sendable("https://x.example/a%20b?c=%C3%BC"), "https://x.example/a%20b?c=%C3%BC")
        self.assertEqual(check.join("https://x.example/", "http://["), "")

    def test_the_weight_of_a_file_is_what_the_server_says(self):
        self.assertEqual(check.weight((200, "", {"content-length": "8000000"}, b"x" * 10, 0)), 8_000_000)
        self.assertEqual(check.weight((200, "", {"content-length": "soon"}, b"x" * 10, 0)), 10)

    def test_the_address_without_a_query_is_the_one_that_stays(self):
        pages = small('<a href="/list/?sort=price">Sorted</a> <a href="/list/">List</a>'); pages["/list/"] = html("List")
        self.assertEqual(sorted(p["url"].split("example")[1] for p in look(pages, loose=("/list/",))["pages"]), ["/", "/about/", "/list/", "/privacy/"])

    def test_a_start_that_ends_somewhere_else_is_said_plainly(self):
        moved = lambda url, follow: (200, "https://parked.example/", {"content-type": HTML}, b"<title>For sale</title>", 0.1)
        self.assertIn("ends at https://parked.example/", check.result(check.Site("https://www.brightwater.example/", web=moved).check())["findings"][0]["why"])
        gone = lambda url, follow: (0, url, {"error": "no such name"}, b"", 0.1)
        self.assertIn("no such name", check.result(check.Site("https://www.brightwater.example/", web=gone).check())["findings"][0]["why"])

    def test_a_charset_nobody_knows_does_not_end_the_check(self):
        pages = small(); pages["/"] = (200, "text/html; charset=klingon-8", html("Brightwater").encode())
        self.assertEqual(bad(look(pages)), set())


class EveryPoint(unittest.TestCase):
    """One small site for each point of the list that the sample website does not have as a mistake."""

    def test_http_parts_on_an_https_page(self):
        self.assertEqual(one(look(small('<img src="http://www.brightwater.example/old.png" alt="Old">')), "mixed")["level"], "stop")

    def test_a_wrong_address_that_answers_as_if_it_were_right(self):
        real = fake(small())
        web = lambda url, follow: (200, url, {"content-type": HTML}, html("Oops").encode(), 0.1) if "does-not-exist" in url else real(url, follow)
        self.assertEqual(one(check.result(check.Site("https://www.brightwater.example/", web=web).check()), "missing")["level"], "soon")

    def test_no_sitemap(self):
        pages = small(); del pages["/sitemap.xml"]
        self.assertEqual(one(look(pages), "sitemap")["level"], "soon")

    def test_a_canonical_that_points_to_another_website(self):
        pages = small(); pages["/about/"] = html("About us").replace("<title>", '<link rel="canonical" href="https://staging.brightwater.example/about/"><title>')
        self.assertEqual(one(look(pages), "canonical")["level"], "stop")

    def test_titles_and_headlines(self):
        pages = small(); pages["/about/"] = html("Brightwater")
        pages["/privacy/"] = html("Privacy").replace("<title>Privacy</title>", "<title></title>").replace("<h1>Privacy</h1>", "<h2>Privacy</h2>")
        data = look(pages)
        self.assertEqual(len(one(data, "titles")["where"]), 3, "two pages share a title and one has none")
        self.assertEqual(one(data, "headline")["where"], ["https://www.brightwater.example/privacy/"])

    def test_a_site_that_collects_data_needs_a_privacy_page(self):
        form = '<form action="/send"><label for="m">Mail</label><input id="m" name="email" type="email"><input name="phone" placeholder="Phone"></form>'
        pages = {k: (v.replace('<a href="/privacy/">Privacy</a>', "") if isinstance(v, str) else v) for k, v in small(form).items() if k != "/privacy/"}
        data = look(pages)
        self.assertEqual(one(data, "privacy")["level"], "stop")
        self.assertEqual(one(data, "labels")["where"], ["https://www.brightwater.example/: phone"])
        self.assertEqual(one(data, "forms")["level"], "ask")

    def test_the_old_google_analytics(self):
        self.assertEqual(one(look(small(tag='<script>ga("create", "UA-1234567-1")</script>')), "oldcounter")["level"], "soon")

    def test_buttons_and_links_need_a_name_and_a_place_to_go(self):
        data = look(small('<button><svg viewBox="0 0 9 9"><path d="M0 0"/></svg></button> <a href="#">More</a> <a href="mailto:hello">Mail us</a> <a href="http://[">Broken</a>'))
        self.assertEqual(one(data, "names")["level"], "soon")
        self.assertEqual(one(data, "empty")["level"], "soon")
        self.assertEqual(len(one(data, "dead")["where"]), 2, "the mail link without an address, and the link nobody can read")

    def test_the_small_things_in_the_head(self):
        bare = lambda v: v.replace('<link rel="icon" href="/icon.svg">', "").replace('<meta property="og:image" content="/share.png">', "").replace('<html lang="en">', "<html>") if isinstance(v, str) else v
        data = look({k: bare(v) for k, v in small().items()})
        self.assertEqual([one(data, id)["level"] for id in ("icon", "sharing", "language")], ["soon", "soon", "soon"])

    def test_a_picture_in_noscript_is_not_looked_at(self):
        asked = []
        self.assertEqual(bad(look(small('<noscript><img src="/lazy.jpg"></noscript>'), asked=asked)), set())
        self.assertEqual([u for u in asked if "lazy" in u], [])


if __name__ == "__main__":
    unittest.main()
