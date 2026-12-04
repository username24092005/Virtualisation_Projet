"""Dependency-free checks for the HTML-only Site A preview."""
from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import unittest
from urllib.request import urlopen

FRONTEND = Path(__file__).resolve().parents[1] / "app" / "frontend"


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.ids = []
        self.labels = []
        self.anchors = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag == "label":
            self.labels.append(attrs.get("for"))
        if tag == "a":
            self.anchors.append(attrs.get("href", ""))


class FrontendTests(unittest.TestCase):
    def setUp(self):
        self.html = (FRONTEND / "index.html").read_text(encoding="utf-8")
        self.page = PageParser()
        self.page.feed(self.html)

    def test_html_only(self):
        self.assertTrue(self.html.lower().startswith("<!doctype html>"))
        for tag, attrs in self.page.tags:
            self.assertNotIn(tag, {"style", "script", "link"})
            self.assertNotIn("style", attrs)
            self.assertFalse(any(key.startswith("on") for key in attrs))
        self.assertEqual(list(FRONTEND.iterdir()), [FRONTEND / "index.html"])

    def test_labels_and_navigation(self):
        self.assertEqual(len(self.page.ids), len(set(self.page.ids)))
        for target in self.page.labels:
            self.assertIn(target, self.page.ids)
        for target in self.page.anchors:
            self.assertTrue(target.startswith("#"))
            self.assertIn(target[1:], self.page.ids)
        for tag, attrs in self.page.tags:
            if tag in {"input", "textarea"}:
                self.assertIn(attrs.get("id"), self.page.labels)

    def test_static_preview_is_explicit(self):
        self.assertIn("Changes are not saved", self.html)
        self.assertIn("No CSS, JavaScript", self.html)
        submits = [attrs for tag, attrs in self.page.tags if tag == "button"]
        self.assertEqual(len(submits), 1)
        self.assertIn("disabled", submits[0])

    def test_served_over_http(self):
        handler = partial(SimpleHTTPRequestHandler, directory=str(FRONTEND))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urlopen(f"http://127.0.0.1:{server.server_port}/", timeout=5) as response:
                self.assertEqual(response.status, 200)
                self.assertIn("text/html", response.headers["Content-Type"])
                self.assertEqual(response.read().decode("utf-8"), self.html)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
