"""Offline discovery tests. No live GitHub access or JS execution."""

import hashlib
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import discover as d


EXTERNAL = "sample-dev/new-games"
SCRIPT = b"function update() { if (input.isPressed) addScore(1); else end(); }\n" + b" " * 400
TEST_LICENSE = b"MIT License\nCopyright test\nPermission is hereby granted fixture"
TEST_HASH = hashlib.sha256(b"Permission is hereby granted fixture").hexdigest()


def entry(path, data):
    digest = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
    return {"mode": "100644", "path": path, "size": len(data), "sha": digest}


class DiscoveryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.files = {
            d.OLD: {"docs/old/main.js": SCRIPT + b"// old"},
            d.OFFICIAL[0]: {"docs/old/main.js": SCRIPT + b"// updated port",
                            "docs/new/main.js": SCRIPT, "docs/_template/main.js": SCRIPT,
                            "docs/../main.js": SCRIPT, "docs/ref_sound/main.js": SCRIPT},
            d.OFFICIAL[1]: {"docs/repeat/main.js": SCRIPT,
                            "docs/audio/main.js": SCRIPT + b'playMml()',
                            "docs/images/main.js": SCRIPT + b'"./sample.png"'},
            EXTERNAL: {"public/third/main.js": SCRIPT + b"// third"},
        }
        for files in self.files.values():
            files["LICENSE"] = TEST_LICENSE
        self.requests = []
        self.apply(patch.object(d.Client, "get", autospec=True, side_effect=self.raw))
        self.apply(patch.object(d.Client, "api", autospec=True, side_effect=self.api))
        self.apply(patch.object(d, "MIT_TERMS", TEST_HASH))

    def apply(self, obj):
        obj.start()
        self.addCleanup(obj.stop)

    def api(self, client, endpoint):
        self.requests.append(endpoint)
        if endpoint.startswith("/search/repositories?"):
            return {"items": [
                {"full_name": repo, "default_branch": "main", "language": "JavaScript",
                 "license": {"spdx_id": license_id}}
                for repo, license_id in [(EXTERNAL, "MIT"), ("../unsafe", "MIT"), ("users/other", "GPL")]
            ]}
        repo = "/".join(endpoint.split("/")[2:4])
        return {"sha": "a" * 40, "tree": [entry(path, data) for path, data in self.files[repo].items()]}

    def raw(self, client, url, cap):
        self.requests.append(url)
        repo, path = url.removeprefix(d.RAW + "/").split("/" + "a" * 40 + "/")
        return self.files[repo][path]

    def test_increments_with_search_and_duplicate_filter(self):
        first = d.discover(self.root, 1)
        self.assertEqual(first["ids"], ["aba-new"])
        second = d.discover(self.root, 12)
        self.assertEqual(second["external"], 1)
        self.assertEqual(second["added"], 1)
        manifest = d.read(self.root / "sources.json", [])
        self.assertEqual([game["slug"] for game in manifest], ["new", "third"])
        for game in manifest:
            data = (self.root / game["file"]).read_bytes()
            self.assertEqual(game["sha256"], hashlib.sha256(data).hexdigest())
            self.assertIn("/" + "a" * 40 + "/", game["url"])
        before = len(self.requests)
        self.assertEqual(d.discover(self.root, 12)["added"], 0)
        self.assertEqual(len(self.requests), before)

    def test_initial_queue_is_resumable(self):
        self.assertEqual(d.discover(self.root, 1, True)["ids"], ["aba-new"])
        self.assertIn("aba-old", d.discover(self.root, 12)["ids"])
        game = next(g for g in d.read(self.root / "sources.json", []) if g["id"] == "aba-old")
        self.assertEqual(game["engine"], "1.0.2")

    def test_legacy_catalog_preserved(self):
        legacy = [{"id": "aba-old", "slug": "old", "source": d.OLD}]
        d.save(self.root / "legacy.json", legacy)
        self.assertNotIn("aba-old", d.discover(self.root, 12, True)["ids"])
        self.assertEqual(d.read(self.root / "legacy.json", []), legacy)

    def test_invalid_license_or_blob(self):
        self.files[EXTERNAL]["LICENSE"] += b" with an added restriction"
        self.assertEqual(d.discover(self.root, 12)["ids"], ["aba-new"])
        client = d.Client(self.root, {}, 1)
        with self.assertRaises(ValueError):
            d.blob(client, d.OLD, "a" * 40, entry("docs/old/main.js", b"tampered"))

    def test_source_outage_backs_off(self):
        with patch.object(d.Client, "api", side_effect=TimeoutError()) as api:
            first = d.discover(self.root, 12)
            self.assertTrue(first["errors"])
            before = api.call_count
            d.discover(self.root, 12)
            self.assertEqual(api.call_count, before)


class TransportTest(unittest.TestCase):
    def test_host_restrictions_and_rate_limit(self):
        client = d.Client(Path.cwd(), {}, 12)
        with patch.object(client.http, "open") as request:
            for url in ["https://api.github.com.evil.example/", "http://api.github.com/",
                        "https://api.github.com@evil.example/"]:
                with self.assertRaises(ValueError):
                    client.get(url, 128)
            request.assert_not_called()
            request.side_effect = HTTPError(d.API, 429, "wait", {"Retry-After": "1800"}, None)
            with self.assertRaises(d.Paused):
                client.get(d.API, 128)
            self.assertGreater(client.state["resume"], time.time() + 1700)
            with self.assertRaises(d.Paused):
                client.get(d.API, 128)
            self.assertEqual(request.call_count, 1)


if __name__ == "__main__":
    unittest.main()
