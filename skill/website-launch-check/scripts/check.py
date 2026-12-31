#!/usr/bin/env python3
"""Goes through a website before it launches and writes down what it finds.

    python3 check.py https://example.com --out findings.json
    python3 check.py https://example.com --before findings.json --out second.json

Only reads: it opens pages the way a visitor does and never sends a form. Needs nothing but Python 3.9+.
Use it on websites that are yours, or that you were asked to check.
"""
import argparse, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urldefrag, urljoin, urlsplit, urlunsplit

AGENT = "Mozilla/5.0 (compatible; website-launch-check/1.1)"
LEFTOVERS = [
    (r"lorem ipsum|dolor sit amet", "Lorem ipsum"),
    (r"\bhello world!|welcome to wordpress\. this is your first post", "The WordPress sample post"),
    (r"this is an example page\. it.s different from a blog post", "The WordPress sample page"),
    (r"just another wordpress site", "Just another WordPress site"),
    (r"\b(?:your|insert|add) (?:text|heading|title|content|headline|tagline|company name) here\b|click edit button to change this text|add your heading text here", "Text of the page builder"),
    (r"\b(?:123[-. ]456[-. ]7890|\(123\) 456-7890|\+?1 ?234 ?567 ?890)\b", "A made-up phone number"),
    (r"\b[\w.]+@(?:example|yourdomain|domain|email|yoursite)\.com\b", "A sample email address"),
    (r"\bTODO\b|\bTBD\b|\bXXX\b", "A note to yourself (TODO)"),
]
STAGING = re.compile(r"^(?:localhost|127\.|0\.0\.0\.0|192\.168\.|10\.)|(?:^|\.)(?:staging|stage|dev|test|preview|local|beta)\d*\.|\.(?:local|test)$|(?:wpengine|kinsta|cloudwaysapps|flywheelsites|myftpupload|netlify\.app|vercel\.app|pantheonsite)\b", re.I)
OPEN_FILES = [("/.env", r"^\s*[A-Z_]+\s*="), ("/.git/config", r"\[core\]"), ("/wp-config.php.bak", r"DB_PASSWORD"), ("/wp-config.php~", r"DB_PASSWORD"), ("/backup.sql", r"INSERT INTO|CREATE TABLE"), ("/debug.log", r"PHP (?:Warning|Notice|Fatal)"), ("/wp-content/debug.log", r"PHP (?:Warning|Notice|Fatal|Deprecated)")]
BIG_IMAGE, HEAVY_PAGE = 500_000, 4_000_000
COUNTERS = [  # visit counters that are not Google's, and site builders that count by themselves
    (r"plausible\.io/js/|<script[^>]+data-domain=", "Plausible"), (r"cdn\.usefathom\.com", "Fathom"), (r"matomo\.js|piwik\.js|_paq\.push", "Matomo"),
    (r"static\.cloudflareinsights\.com/beacon", "Cloudflare Web Analytics"), (r"scripts\.simpleanalyticscdn\.com", "Simple Analytics"),
    (r"umami\.is/script\.js|data-website-id=", "Umami"), (r"gc\.zgo\.at/count\.js", "GoatCounter"), (r"static\.getclicky\.com", "Clicky"),
    (r"js\.hs-scripts\.com|js\.hs-analytics\.net", "HubSpot"), (r"clarity\.ms/tag", "Microsoft Clarity"),
    (r"ShopifyAnalytics|cdn\.shopify\.com/s/trekkie", "Shopify"), (r"Static\.SQUARESPACE_CONTEXT", "Squarespace"), (r"static\.parastorage\.com", "Wix"),
]
ACTS = re.compile(r"(?i)[?&](?:add-to-cart|remove_item|undo_item|add_to_wishlist|_wpnonce|replytocom)=|[?&]action=(?:logout|delete|trash|remove)\b|/(?:logout|log-out|signout|sign-out)/?(?:[?#]|$)")  # links that do something when they are opened


def many(things, one, more):
    n = len(things)
    return "Yes" if not n else f"{n} {one if n == 1 else more}"


def join(base, link):
    """urljoin that survives an address nobody can read. Then it gives back nothing."""
    try: return urljoin(base, link.strip())
    except ValueError: return ""


def sendable(url):
    """The address the way a browser sends it: a space becomes %20 and ü becomes %C3%BC. Links are often typed like that."""
    p = urlsplit(url)
    host = p.netloc
    if not host.isascii():
        try: host = host.encode("idna").decode("ascii")
        except UnicodeError: pass
    return urlunsplit((p.scheme, host, quote(p.path, safe="/%:@!$&'()*+,;=~-._"), quote(p.query, safe="/%:@!$&'()*+,;=?~-._"), ""))


def weight(answer):
    """Bytes of a file. The check stops reading after 3 MB, so it also looks at what the server says."""
    said = answer[2].get("content-length", "")
    return max(len(answer[3]), int(said) if said.isdigit() else 0)


class Page(HTMLParser):
    def __init__(self, url, body):
        super().__init__(convert_charrefs=True)
        self.url, self.title, self.lang, self.metas, self.links, self.images, self.assets, self.scripts = url, "", None, [], [], [], [], []
        self.h1, self.forms, self.canonical, self.icon, self.words, self.labels, self.unnamed = [], [], None, False, [], set(), 0
        self._in, self._skip, self._form, self._name, self._raw, self._svg, self._noscript, self._was = None, 0, None, None, body, 0, 0, None
        self.feed(body)
        self.text = re.sub(r"\s+", " ", " ".join(self.words)).strip()

    def handle_starttag(self, tag, pairs):
        a = {k: (v or "") for k, v in pairs}
        if tag == "html": self.lang = a.get("lang")
        elif tag == "title":
            if self._svg: self._was, self._in = self._in, "icon"  # the name of an icon is not the title of the page
            else: self._in = "title"
        elif tag == "h1": self._in = "h1"; self.h1.append("")
        elif tag == "meta": self.metas.append(a)
        elif tag == "link":
            rel = a.get("rel", "").lower().split()
            if "canonical" in rel: self.canonical = a.get("href")
            if "icon" in rel: self.icon = True
            if "stylesheet" in rel and a.get("href"): self.assets.append(a["href"])
        elif tag == "script":
            self._skip += 1
            if a.get("src"): self.assets.append(a["src"]); self.scripts.append(a["src"])
            else: self._in = "script"; self.scripts.append("")
        elif tag in ("style", "noscript", "template"): self._skip += 1; self._noscript += tag == "noscript"
        elif tag == "a":
            self.links.append(a.get("href")); self._name = ["a", bool(a.get("aria-label") or a.get("title"))]
        elif tag == "button": self._name = ["button", bool(a.get("aria-label") or a.get("title"))]
        elif tag == "img":
            src = a.get("src") or a.get("data-src") or a.get("data-lazy-src") or ""
            pixel = a.get("width") in ("0", "1") or a.get("height") in ("0", "1")  # it counts visits and shows nothing
            if src and not src.startswith("data:") and not pixel and not self._noscript: self.images.append((src, a.get("alt")))
            if self._name and a.get("alt"): self._name[1] = True
        elif tag in ("iframe", "video", "source", "audio") and a.get("src") and not self._noscript: self.assets.append(a["src"])
        elif tag == "form": self._form = {"action": a.get("action", ""), "fields": []}; self.forms.append(self._form)
        elif tag == "label": self.labels.add(a.get("for", ""))
        if tag in ("input", "textarea", "select") and self._form is not None and a.get("type", "text") not in ("hidden", "submit", "button", "image", "reset"):
            self._form["fields"].append({"id": a.get("id"), "named": bool(a.get("aria-label") or a.get("aria-labelledby") or a.get("title")), "what": a.get("name") or a.get("placeholder") or a.get("type", tag)})
        if tag == "svg":
            self._svg += 1
            if self._name and a.get("aria-label"): self._name[1] = True

    def handle_endtag(self, tag):
        if tag == "title" and self._in == "icon": self._in = self._was
        elif tag in ("title", "h1"): self._in = None
        elif tag == "svg":
            self._svg = max(0, self._svg - 1)
            if not self._svg and self._in == "icon": self._in = self._was
        elif tag in ("script", "style", "noscript", "template"):
            self._skip = max(0, self._skip - 1); self._in = None
            if tag == "noscript": self._noscript = max(0, self._noscript - 1)
        elif tag == "form": self._form = None
        elif tag in ("a", "button") and self._name:
            if self._name[0] == tag and not self._name[1]: self.unnamed += 1
            if self._name[0] == tag: self._name = None

    def handle_data(self, data):
        if self._in == "icon":  # it names the link around it, and it is no text on the page
            if self._name and data.strip(): self._name[1] = True
            return
        if self._in == "title": self.title += data
        elif self._in == "script": self.scripts[-1] += data
        if self._in == "h1": self.h1[-1] += data
        if not self._skip and self._in != "title" and data.strip():
            self.words.append(data)
            if self._name: self._name[1] = True

    def meta(self, name):
        for m in self.metas:
            if (m.get("name") or m.get("property") or "").lower() == name: return m.get("content", "")
        return None


class Site:
    def __init__(self, start, limit=60, web=None):
        parts = urlsplit(start if "://" in start else "https://" + start)
        self.start = urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))
        self.host, self.scheme, self.limit = parts.hostname, parts.scheme, limit
        self.folder = parts.path[: parts.path.rfind("/") + 1] or "/"  # a site that lives in a folder ends there
        self.web = web  # the tests and the demo page answer for a website that does not exist
        self.pages, self.answers, self.findings = {}, {}, []

    def ask(self, url, follow=True, method="GET", most=3_000_000):
        """Returns status, final address, headers, body and seconds. Status 0 means that nothing answered."""
        key = (url, follow, method)
        if key in self.answers: return self.answers[key]
        if self.web: return self.answers.setdefault(key, self.web(url, follow))
        import ssl  # only here: the demo page runs this file in a browser, where there is no network module
        from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

        class Stay(HTTPRedirectHandler):
            def redirect_request(self, *a): return None

        opener = build_opener(HTTPSHandler(context=ssl.create_default_context()), *([] if follow else [Stay()]))
        began = time.time()
        try:
            sent = sendable(url)
            with opener.open(Request(sent, headers={"User-Agent": AGENT, "Accept": "*/*"}, method=method), timeout=20) as r:
                result = (r.status, url if r.url == sent else r.url, {k.lower(): v for k, v in r.headers.items()}, r.read(most), time.time() - began)
        except HTTPError as e:
            try: body = e.read(200_000)
            except Exception: body = b""
            result = (e.code, url, {k.lower(): v for k, v in (e.headers or {}).items()}, body, time.time() - began)
        except ssl.SSLError as e: result = (0, url, {"error": f"certificate: {e.reason}"}, b"", time.time() - began)
        except URLError as e: result = (0, url, {"error": f"certificate: {e.reason.reason}" if isinstance(e.reason, ssl.SSLError) else str(e.reason)}, b"", time.time() - began)
        except Exception as e: result = (0, url, {"error": str(e) or type(e).__name__}, b"", time.time() - began)  # one odd address must not end the whole check
        self.answers[key] = result
        return result

    def ask_all(self, urls):
        if self.web: return [self.ask(u) for u in urls]
        with ThreadPoolExecutor(8) as pool: return list(pool.map(self.ask, urls))

    def mine(self, url):
        try: host = urlsplit(url).hostname or ""
        except ValueError: return False
        return host.removeprefix("www.") == self.host.removeprefix("www.")

    def inside(self, url):
        return self.mine(url) and (urlsplit(url).path or "/").startswith(self.folder)

    def note(self, id, level, title, answer, why="", fix="", where=()):
        self.findings.append({"id": id, "level": level, "title": title, "answer": answer, "why": why, "fix": fix, "where": [str(w) for w in where][:40]})

    def crawl(self):
        queue, seen = [self.start], {self.start}
        robots = self.ask(urljoin(self.start, "/robots.txt"))
        self.robots = robots[3].decode("utf-8", "replace") if robots[0] == 200 and "html" not in robots[2].get("content-type", "") else ""
        self.sitemap = []
        for address in re.findall(r"(?im)^sitemap:\s*(\S+)", self.robots) or [urljoin(self.start, p) for p in ("/sitemap.xml", "/wp-sitemap.xml", "/sitemap_index.xml")]:
            self.read_sitemap(address, 0)
        for u in self.sitemap:
            if self.inside(u) and u not in seen: seen.add(u); queue.append(u)
        twins, copies = {}, {}  # the same page under many ?query addresses is opened a few times at most, and counts once
        while queue and len(self.pages) < self.limit:
            queue = [u for u in queue if "?" not in u or copies.get(u.split("?")[0], 0) < 2]
            batch, queue = queue[: min(8, self.limit - len(self.pages))], queue[min(8, self.limit - len(self.pages)):]
            for url, (status, final, headers, body, seconds) in zip(batch, self.ask_all(batch)):
                kind = headers.get("content-type", "")
                if status == 200 and "html" in kind and self.mine(final):
                    final = urldefrag(final)[0]
                    if final in self.pages: continue
                    charset = re.search(r"charset=([\w-]+)", kind)
                    try: text = body.decode(charset.group(1) if charset else "utf-8", "replace")
                    except LookupError: text = body.decode("utf-8", "replace")
                    page = Page(final, text)
                    page.seconds, page.size, page.headers = seconds, len(body), headers
                    same = (final.split("?")[0], page.title.strip(), page.meta("description") or "", " ".join(page.h1).strip())
                    if same in twins:
                        copies[same[0]] = copies.get(same[0], 0) + 1
                        if "?" in final: continue
                        del self.pages[twins[same]]  # keep the address without a query
                    twins[same] = final; self.pages[final] = page
                    for link in page.links:
                        if not link or re.match(r"(?i)(mailto|tel|javascript|sms|whatsapp):", link) or ACTS.search(link): continue
                        to = urldefrag(join(final, link))[0]
                        if self.inside(to) and to not in seen and to.startswith("http") and not re.search(r"(?i)\.(pdf|jpe?g|png|gif|webp|avif|svg|zip|mp4|docx?|xlsx?|ics)$|/wp-(admin|login|json)", urlsplit(to).path):
                            seen.add(to); queue.append(to)

    def read_sitemap(self, address, depth):
        status, _, _, body, _ = self.ask(address)
        if status != 200 or depth > 2: return
        for loc in re.findall(rb"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]]+)", body)[:500]:
            url = loc.decode("utf-8", "replace").strip()
            if url.endswith(".xml"): self.read_sitemap(url, depth + 1)
            else: self.sitemap.append(url)

    # ---- The points of the list ----

    def check(self):
        self.crawl()
        pages = list(self.pages.values())
        if not pages:
            status, final, headers, _, _ = self.ask(self.start)
            if status in (401, 403, 429, 503): self.note("opens", "stop", "This check can read the website", "No", f"{self.start} answered with status {status}. That is often a firewall or a bot protection: it turns programs away, and people with a browser still get in.", "Open the address in a browser. If it loads there, the site is not down. Let the firewall pass this check for a moment, or go through the points by hand.")
            elif status == 200: self.note("opens", "stop", "The website opens", "No", f"{self.start} ends at {final}, and that is another website or not a page.", "Check the address. If the site has moved, run this check on the new address.")
            else: self.note("opens", "stop", "The website opens", "No", f"{self.start} answered with {headers.get('error') or f'status {status}'}.", "Check the address, the domain settings and the server.")
            return self
        self.testing = bool(STAGING.search(self.host))
        if self.testing: self.note("address", "ask", "The site is at its final address", "Not yet", f"{self.host} looks like a test address.", "Move it, then run this check again on the final address.")
        self.doors(pages); self.search(pages); self.words(pages); self.links(pages); self.looks(pages); self.people(pages); self.safety(pages)
        return self

    def doors(self, pages):
        if self.scheme == "https" or any(u.startswith("https") for u in self.pages):
            plain = self.ask(self.start.replace("https://", "http://", 1), follow=False)
            to = plain[2].get("location", "")
            safe = plain[0] in (301, 302, 307, 308) and to.startswith("https://") or plain[0] == 0
            self.note("https", "fine" if safe else "stop", "Old http addresses lead to the safe one", "Yes" if safe else "No", "" if safe else "Visitors who type the address without https see a warning in the browser.", "" if safe else "Turn on the redirect from http to https at the host.")
        else: self.note("https", "stop", "The site is safe to open (https)", "No", "Browsers warn every visitor, and forms send their content in the open.", "Get a certificate at the host, most give it for free.")
        if self.scheme == "https" and not self.web:
            import socket, ssl
            try:
                with ssl.create_default_context().wrap_socket(socket.create_connection((self.host, 443), timeout=10), server_hostname=self.host) as s: ends = ssl.cert_time_to_seconds(s.getpeercert()["notAfter"])
                days = int((ends - time.time()) / 86400)
                self.note("certificate", "fine" if days > 20 else "stop" if days < 5 else "soon", "The certificate is valid for", f"{days} days", "" if days > 20 else "When it ends, browsers block the site.", "" if days > 20 else "Check that it renews by itself.")
            except (OSError, ValueError): pass
        parts = self.host.removeprefix("www.").split(".")
        if len(parts) > 2 and len(parts[-2]) > 3: return self.wrong_address()  # a subdomain like shop.example.com has no www
        home = urlsplit(self.ask(self.start)[1])  # where the typed address ends is the real one, with or without www
        real = home.hostname if home.hostname and self.mine(home.geturl()) else self.host
        twin = real.removeprefix("www.") if real.startswith("www.") else "www." + real
        try: port = f":{home.port}" if home.port else ""
        except ValueError: port = ""
        other = f"{home.scheme or self.scheme}://{twin}{port}/"
        a = self.ask(other)
        ok = a[0] != 0 and (urlsplit(a[1]).hostname or "") == real
        self.note("www", "fine" if ok else "soon", "With and without www is the same site", "Yes" if ok else "No answer" if a[0] == 0 else "Two sites", "" if ok else "People type both. Google may count them as two websites.", "" if ok else f"Redirect {twin} to {real}.")
        self.wrong_address()

    def wrong_address(self):
        missing = self.ask(urljoin(self.start, "/this-page-does-not-exist-481516"))
        self.note("missing", "fine" if missing[0] in (404, 410) else "soon", "A wrong address says so", "Yes" if missing[0] in (404, 410) else "No", "" if missing[0] in (404, 410) else "Old and misspelled links end on a page that looks fine to Google but is not.", "" if missing[0] in (404, 410) else "Make the server answer with 404 and show a page that leads back.")

    def search(self, pages):
        hidden = [p.url for p in pages if "noindex" in (p.meta("robots") or "").lower() or "noindex" in p.headers.get("x-robots-tag", "").lower()]
        blocked = bool(re.search(r"(?ims)^user-agent:\s*\*\s*$(?:(?!^user-agent:).)*?^disallow:\s*/\s*$", self.robots))
        whole = blocked or len(hidden) > len(pages) / 2 or self.start in hidden
        self.note("google", "ask" if whole and self.testing else "stop" if whole else "soon" if hidden else "fine", "Google may show the site", "Not yet" if whole and self.testing else "No" if whole else "Not every page" if hidden else "Yes", "The site tells search engines to stay away. That is right while you build and wrong when you launch." if whole else "These pages tell search engines to stay away." if hidden else "", ("Take the ban out of robots.txt. " if blocked else "") + ("In WordPress: Settings, Reading, untick \"Discourage search engines\"." if hidden else "") if whole or hidden else "", ["robots.txt"] * blocked + hidden)
        self.note("sitemap", "fine" if self.sitemap else "soon", "There is a sitemap", f"{len(self.sitemap)} pages" if self.sitemap else "No", "" if self.sitemap else "It tells search engines which pages there are.", "" if self.sitemap else "An SEO plugin makes one. Then add it in Google Search Console.")
        away = [f"{p.url} points to {p.canonical}" for p in pages if p.canonical and not self.mine(join(p.url, p.canonical))]
        if away: self.note("canonical", "stop", "Every page names its own address", "No", "These pages tell Google that the real page is on another website.", "Change the site address in the settings, or the canonical address in the SEO plugin.", away)
        for id, title, get, short in (("titles", "Every page has its own title", lambda p: p.title.strip(), "title"), ("descriptions", "Every page has its own description", lambda p: (p.meta("description") or "").strip(), "description")):
            none = [f"{p.url} has none" for p in pages if not get(p)]
            groups = {}
            for p in pages:
                if get(p): groups.setdefault(get(p), []).append(p.url)
            twins = [f"{u} shares \"{text[:60]}\"" for text, urls in groups.items() if len(urls) > 1 for u in urls]
            bad = none + twins
            self.note(id, "fine" if not bad else "soon", title, many(bad, "does not", "do not"), "" if not bad else f"The {short} is what people see in the search results.", "" if not bad else f"Write one {short} for each page.", bad)
        heads = [p.url for p in pages if not any(h.strip() for h in p.h1)]
        self.note("headline", "fine" if not heads else "soon", "Every page has a main headline", many(heads, "does not", "do not"), "" if not heads else "Screen readers and search engines look for it first.", "" if not heads else "Mark the headline as H1.", heads)

    def words(self, pages):
        left = []
        for p in pages:
            for pattern, name in LEFTOVERS:
                m = re.search(pattern, f"{p.title} {p.text} {p.meta('description') or ''}", re.I if "TODO" not in pattern else 0)
                if m: left.append(f"{p.url}: {name}")
        self.note("leftovers", "stop" if left else "fine", "No text is left from building", many(left, "place", "places"), "" if not left else "Visitors see that the site is not finished.", "" if not left else "Replace it or delete the page.", left)
        old = [(p.url, int(y)) for p in pages for y in re.findall(r"(?:©|\(c\)|copyright)\s*(?:\d{4}\s*[-–]\s*)?(20\d\d)\b", p.text, re.I)]
        stale = sorted({f"{y}" for _, y in old if y < date.today().year})
        if old: self.note("year", "soon" if stale else "fine", "The year at the bottom is right", "Yes" if not stale else f"It says {stale[0]}", "" if not stale else "It makes the site look left alone.", "" if not stale else "Let the theme fill in the year by itself.")

    def links(self, pages):
        targets, dead, empty, staging = {}, [], [], []
        for p in pages:
            for link in p.links:
                if link is None or re.match(r"(?i)javascript:", link) or link.strip() == "#" or link.strip() == "": empty.append(p.url); continue
                if re.match(r"(?i)mailto:", link):
                    if not re.match(r"(?i)mailto:[^@\s?]+@[^@\s?]+\.\w{2,}", link): dead.append(f"{p.url}: the mail link \"{link}\"")
                    continue
                if re.match(r"(?i)tel:", link):
                    if len(re.sub(r"\D", "", link)) < 6: dead.append(f"{p.url}: the phone link \"{link}\"")
                    continue
                if re.match(r"(?i)(sms|whatsapp):", link) or ACTS.search(link): continue
                to = join(p.url, link)
                if not to: dead.append(f"{p.url}: the link \"{link[:80]}\""); continue
                targets.setdefault(urldefrag(to)[0], set()).add(p.url)
            for src, _ in p.images: targets.setdefault(join(p.url, src), set()).add(p.url)
            for src in p.assets: targets.setdefault(join(p.url, src), set()).add(p.url)
        targets.pop("", None)
        for url, on in targets.items():
            host = urlsplit(url).hostname or ""
            if not self.mine(url) and STAGING.search(host): staging += [f"{u} leads to {url}" for u in sorted(on)]
        check = [u for u in targets if u.startswith("http") and u not in self.pages and (self.mine(u) or not STAGING.search(urlsplit(u).hostname or ""))][:400]
        answers = dict(zip(check, self.ask_all(check)))
        self.sizes = {u: weight(a) for u, a in answers.items() if a[0] == 200}
        for u, a in answers.items():
            if a[0] in (404, 410) or (self.mine(u) and (a[0] == 0 or 500 <= a[0] < 600)): dead += [f"{on}: {u} ({'no answer' if a[0] == 0 else a[0]})" for on in sorted(targets[u])]
        self.note("staging", "stop" if staging else "fine", "No link leads back to the test site", many(staging, "does", "do"), "" if not staging else "Visitors end up on the test site, or on nothing when it is switched off.", "" if not staging else "Search and replace the old address in the database.", staging)
        self.note("dead", "stop" if dead else "fine", "Every link and picture works", many(dead, "does not", "do not"), "" if not dead else "A dead end loses the visitor.", "" if not dead else "Correct the address or take the link out.", dead)
        if empty: self.note("empty", "soon", "Every link goes somewhere", many(empty, "goes nowhere", "go nowhere"), "They look like links, and nothing happens.", "Give them an address, or make them plain text.", sorted(set(empty)))

    def looks(self, pages):
        narrow = [p.url for p in pages if "width" not in (p.meta("viewport") or "")]
        self.note("phone", "stop" if narrow else "fine", "Pages fit on a phone", many(narrow, "does not", "do not"), "" if not narrow else "Phones show these pages tiny, like a computer screen from far away.", "" if not narrow else "Add the viewport line to the head of the page.", narrow)
        big = sorted(((s, u) for u, s in self.sizes.items() if s > BIG_IMAGE and any(join(p.url, i) == u for p in pages for i, _ in p.images)), reverse=True)
        self.note("pictures", "soon" if big else "fine", "Pictures are light enough", many(big, "is too big", "are too big"), "" if not big else "On a phone connection they take seconds to appear.", "" if not big else "Save them smaller, as WebP, about as wide as they are shown.", [f"{u} ({s / 1e6:.1f} MB)" for s, u in big])
        slow = [f"{p.url} ({p.seconds:.1f} seconds)" for p in pages if p.seconds > 1.5]
        if not self.web: self.note("speed", "soon" if slow else "fine", "The server answers quickly", many(slow, "slow page", "slow pages"), "" if not slow else "This is the wait before anything shows at all.", "" if not slow else "Turn on page caching at the host or with a plugin.", slow)
        icon = any(p.icon for p in pages) or self.ask(urljoin(self.start, "/favicon.ico"))[0] == 200
        self.note("icon", "fine" if icon else "soon", "The browser tab has an icon", "Yes" if icon else "No", "" if icon else "Without it the tab shows an empty sheet.", "" if icon else "In WordPress: Settings, General, Site Icon.")
        home = self.pages.get(self.start) or pages[0]
        share = bool(home.meta("og:title") and home.meta("og:image"))
        self.note("sharing", "fine" if share else "soon", "A shared link shows a picture", "Yes" if share else "No", "" if share else "In WhatsApp or on Facebook the link appears without a picture.", "" if share else "Set a sharing picture in the SEO plugin.")

    def people(self, pages):
        blind = sorted({f"{p.url}: {src.split('/')[-1][:60]}" for p in pages for src, alt in p.images if alt is None})
        self.note("alt", "soon" if blind else "fine", "Pictures are described for blind visitors", many(blind, "is not", "are not"), "" if not blind else "Screen readers read out the file name instead.", "" if not blind else "Write what the picture shows into the alternative text. Leave it empty for decoration.", blind)
        nolang = [p.url for p in pages if not p.lang]
        if nolang: self.note("language", "soon", "Every page names its language", many(nolang, "does not", "do not"), "Screen readers and translators guess, often wrong.", "Set the site language in the settings.", nolang)
        unnamed = [f"{p.url} ({p.unnamed})" for p in pages if p.unnamed]
        if unnamed: self.note("names", "soon", "Every button and link has a name", "Some do not", "An icon alone says nothing to a screen reader.", "Add a label to icon buttons and icon links.", unnamed)
        forms = [(p, f) for p in pages for f in p.forms if len(f["fields"]) > 1 or any(re.search("mail", str(x["what"]), re.I) for x in f["fields"])]
        mute = sorted({f"{p.url}: {x['what']}" for p, f in forms for x in f["fields"] if not x["named"] and (not x["id"] or x["id"] not in p.labels)})
        if forms: self.note("labels", "soon" if mute else "fine", "Every form field says what it is for", many(mute, "does not", "do not"), "" if not mute else "The grey words in a field are gone as soon as somebody types.", "" if not mute else "Give every field a label.", mute)
        if forms: self.note("forms", "ask", "Somebody sent every form once", f"{len({p.url for p, _ in forms})} to try", "This check never sends a form. A form that looks fine can still send its mail to nobody.", "Send each one yourself, and look where it arrives.", sorted({p.url for p, _ in forms}))
        privacy = any(re.search(r"privacy|datenschutz|confidential|privacidad|privacy-policy", l or "", re.I) for p in pages for l in p.links)
        tags = sorted({t for p in pages for s in p.scripts for t in re.findall(r"\b(G-[A-Z0-9]{6,}|GTM-[A-Z0-9]{5,}|UA-\d+-\d+)\b", s)} | {t for p in pages for t in re.findall(r"googletagmanager\.com/(?:gtag/js|gtm\.js|ns\.html)\?id=([\w-]+)", p._raw)})
        others = sorted({name for p in pages for pattern, name in COUNTERS if re.search(pattern, p._raw)})
        counted = tags or others
        if forms or counted: self.note("privacy", "fine" if privacy else "stop", "There is a privacy page", "Yes" if privacy else "No", "" if privacy else "The site collects data from visitors. Most countries ask for a page that explains it.", "" if privacy else "Write one and link it at the bottom of every page.")
        has = (lambda p: any(t in p._raw for t in tags)) if tags else (lambda p: any(re.search(pattern, p._raw) for pattern, _ in COUNTERS))
        without = [p.url for p in pages if counted and not has(p)]
        level, answer = ("soon", "No") if not counted else ("soon", many(without, "page is not", "pages are not")) if without else ("fine", ", ".join(counted))
        self.note("counting", level, "Visits are counted", answer, "You will not know who came, or if the launch worked." if not counted else "Visits to these pages are missing in your numbers." if without else "", "Add Google Analytics or another counter before the first visitor comes." if not counted else "Put the tag into the header that all pages share." if without else "", without)
        dead = [t for t in tags if t.startswith("UA-")]
        if dead: self.note("oldcounter", "soon", "The visit counter is a current one", "No", f"{dead[0]} belongs to the old Google Analytics, which stopped counting in 2023.", "Replace it with a GA4 tag.")

    def safety(self, pages):
        mixed = sorted({f"{p.url}: {u}" for p in pages if p.url.startswith("https") for u in [s for s, _ in p.images] + p.assets + [f["action"] for f in p.forms] if u.startswith("http://")})
        self.note("mixed", "stop" if mixed else "fine", "Everything on the page comes over https", many(mixed, "part does not", "parts do not"), "" if not mixed else "Browsers block these parts, so the picture or the form is missing.", "" if not mixed else "Change http:// to https:// in these addresses.", mixed)
        found = []
        for path, sign in OPEN_FILES:
            status, _, headers, body, _ = self.ask(urljoin(self.start, path), most=20_000)
            if status == 200 and "html" not in headers.get("content-type", "") and re.search(sign, body.decode("utf-8", "replace"), re.M): found.append(path)
        self.note("files", "stop" if found else "fine", "No private file is open to everybody", many(found, "is open", "are open"), "" if not found else "These files can hold passwords. Anybody can read them right now.", "" if not found else "Delete them from the server, then change every password that was in them.", found)


def result(site, before=None):
    """The findings as they are written to the file, in the order of the checklist."""
    order = {"stop": 0, "soon": 1, "ask": 2, "fine": 3}
    found = sorted(site.findings, key=lambda f: order[f["level"]])
    if before:
        earlier = {f["id"]: f for f in before["findings"] if f["level"] in ("stop", "soon")}
        for f in found:
            if f["level"] == "fine" and f["id"] in earlier: f["fixed"] = True
        now = {f["id"] for f in found}
        found += [{**f, "level": "fine", "answer": "Yes", "why": "", "fix": "", "where": [], "fixed": True} for id, f in earlier.items() if id not in now]
    return {"site": site.start, "host": site.host, "checked": datetime.now().astimezone().isoformat(timespec="minutes"), "pages": [{"url": u, "title": p.title.strip()} for u, p in site.pages.items()], "more_pages": len(site.pages) >= site.limit, "findings": found, "read": []}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("address"); p.add_argument("--out", default="findings.json"); p.add_argument("--max", type=int, default=60, help="most pages to open")
    p.add_argument("--before", help="findings of an earlier check, to see what was fixed")
    a = p.parse_args()
    for stream in (sys.stdout, sys.stderr):  # a Windows console cannot show every letter, and that must not end the check
        try: stream.reconfigure(errors="backslashreplace")
        except Exception: pass
    site = Site(a.address, a.max).check()
    before = json.load(open(a.before, encoding="utf-8")) if a.before else None
    data = result(site, before)
    json.dump(data, open(a.out, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    count = lambda level: sum(f["level"] == level for f in data["findings"])
    print(f"{site.host}: {len(site.pages)} pages, {count('stop')} to fix before launch, {count('soon')} for the first week, {count('fine')} fine. Written to {a.out}")
    for f in data["findings"]:
        if f["level"] != "fine": print(f"  [{f['level']}] {f['id']}: {f['title']}: {f['answer']}" + "".join(f"\n        {w}" for w in f["where"][:4]))
    thin = [p.url for p in site.pages.values() if len(p.text) < 200]
    if thin: print(f"  Almost no text in the code of {len(thin)} pages, for example {thin[0]}. If a browser shows more there, JavaScript builds the page: look at it in a browser.")


if __name__ == "__main__":
    try: main()
    except KeyboardInterrupt: sys.exit(130)
