"""Discover MIT-licensed standalone crisp-game-lib scripts. Never execute them here.

Keep downloaded data out of the repository. Static checks only reduce noise.
The player must provide its own browser sandbox, network block and timeouts.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit, urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
OLD = "abagames/crisp-game-lib-games"
OFFICIAL = ["abagames/crisp-game-lib-11-games", "abagames/crisp-game-lib-12-games"]
QUERIES = (
    "crisp-game-lib license:mit",
    '"crisp-game-lib" in:readme language:JavaScript license:mit',
    '"crisp-game-lib" in:readme language:TypeScript license:mit',
)
PATH = re.compile(r"(?:(?:docs|public|games)/)?([a-zA-Z0-9][a-zA-Z0-9_-]{0,45})/main\.js")
REPO = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}")
BRANCH = re.compile(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,99}")
REVISION = re.compile(r"[a-f0-9]{40}")
# Full MIT grant and disclaimer, starting at "Permission is hereby granted",
# with whitespace normalized. Require the copyright line separately.
MIT_TERMS = "fe2a9817987f862eaced948f0468c7f51d2fedfc48c5c505b246a49a3870e9a5"
FORBIDDEN = re.compile(
    r"\b(?:import|export|require|eval|(?-i:Function)|WebAssembly|window|document|globalThis|"
    r"fetch|navigator|XMLHttpRequest|WebSocket|EventSource|Worker|location|postMessage|"
    r"indexedDB|localStorage|sessionStorage|setTimeout|setInterval|Audio|AudioContext|"
    r"playMml|bgmMml|playBgm|playMusic|mml|music|audioFiles|imageFiles|multiplayer)\b|"
    r"https?://|data:|\bopen\s*\(|\.(?:png|gif|jpe?g|webp|mp3|wav|ogg|m4a|mid|svg)\b", re.I)
RECOVERABLE = (OSError, ValueError, KeyError, TypeError)


class Paused(Exception):
    pass


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Client:
    """No credentials or redirects. One request at a time with per-run limits."""

    def __init__(self, root, state, limit):
        self.root = root
        self.http = build_opener(NoRedirects)
        self.state = state
        self.budget = min(limit + 18, 60)
        self.deadline = time.monotonic() + 52
        self.last = 0

    def get(self, url, cap):
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc not in {"api.github.com", "raw.githubusercontent.com"}:
            raise ValueError("invalid host")
        if self.budget <= 0 or time.time() < self.state.get("resume", 0) or time.monotonic() > self.deadline:
            raise Paused()
        self.budget -= 1
        time.sleep(max(0, self.last + 1 - time.monotonic()))
        self.last = time.monotonic()
        req = Request(url, headers={"User-Agent": "arcade-lab-discovery/1.0"})
        try:
            with self.http.open(req, timeout=10) as response:
                result = response.read(cap + 1)
                if response.headers.get("X-RateLimit-Remaining") == "0":
                    self.state["resume"] = int(response.headers["X-RateLimit-Reset"])
        except HTTPError as exc:
            if exc.code in {403, 429}:
                self.state["resume"] = max(time.time() + 900, float(exc.headers.get("X-RateLimit-Reset", 0)),
                                           time.time() + float(exc.headers.get("Retry-After", 0)))
                raise Paused() from exc
            raise
        if len(result) > cap:
            raise ValueError("oversized response")
        return result

    def api(self, endpoint):
        result = json.loads(self.get(API + endpoint, 3_000_000))
        if not isinstance(result, dict):
            raise ValueError("unexpected API response")
        return result


def save(path, data):
    if not isinstance(data, bytes):
        data = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(data)
    try:
        os.replace(stream.name, path)
    finally:
        Path(stream.name).unlink(missing_ok=True)


def read(path, default):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default


def blob(client, repo, commit, entry):
    if not REPO.fullmatch(repo) or not REVISION.fullmatch(commit):
        raise ValueError("invalid repository or revision")
    data = client.get(f"{RAW}/{repo}/{commit}/{entry['path']}", 48_000)
    git_hash = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
    if git_hash != entry["sha"]:
        raise ValueError("blob version mismatch")
    return data


def is_mit(data):
    text = " ".join(data.decode("utf-8-sig").split())
    header, start, rest = text.partition("Permission is hereby granted")
    return ("copyright" in header.lower() and "mit license" in header.lower()
            and hashlib.sha256((start + rest).encode()).hexdigest() == MIT_TERMS)


def catalog(client, repo, branch):
    if not REPO.fullmatch(repo) or not BRANCH.fullmatch(branch):
        raise ValueError("unexpected repository or branch")
    tree = client.api(f"/repos/{repo}/git/trees/{branch}?recursive=1")
    commit = tree["sha"]
    if tree.get("truncated") or not REVISION.fullmatch(commit):
        raise ValueError("incomplete tree")
    files = [row for row in tree["tree"] if row.get("mode") == "100644"]
    license_entry = next((row for row in files if row["path"].lower() in
                          {"license", "license.txt", "license.md"}), None)
    if not license_entry:
        return []
    candidates = []
    for entry in files:
        match = PATH.fullmatch(entry["path"])
        if not match or not 400 <= entry["size"] <= 48_000:
            continue
        slug = match[1]
        if slug.lower().startswith(("ref_", "example", "template", "tutorial", "duel", "multiplayer")):
            continue
        candidates.append({"path": entry["path"], "slug": slug, "sha": entry["sha"],
                           "repo": repo, "commit": commit, "license": license_entry["path"]})
    if not candidates:
        return []
    license_text = blob(client, repo, commit, license_entry)
    if not is_mit(license_text):
        return []
    save(client.root / "games" / f"{repo.replace('/', '-')}-{commit}.LICENSE.txt", license_text)
    return candidates[:400]


def name(item):
    if item["repo"] in OFFICIAL + [OLD]:
        return "aba-" + item["slug"].lower()
    tag = hashlib.sha256((item["repo"] + "/" + item["path"]).encode()).hexdigest()[:10]
    return "g-" + item["slug"].lower().replace("_", "-")[:24] + "-" + tag


def compatible(script):
    return bool(not FORBIDDEN.search(script)
                and re.search(r"\bfunction\s+update\s*\(\s*\)", script)
                and re.search(r"\binput\b", script)
                and re.search(r"\b(?:addScore|score)\b", script)
                and re.search(r"\bend\s*\(", script))


def search(client, state):
    """Rotate queries and pages, favoring newly updated repositories."""
    other = state.setdefault("repos", {})
    if state.get("search_after", 0) > time.time():
        return
    idx = state.get("query", 0) % len(QUERIES)
    page = state.setdefault("pages", {}).get(str(idx), 1)
    params = urlencode({"q": QUERIES[idx], "sort": "updated", "per_page": 60, "page": page})
    result = client.api("/search/repositories?" + params)
    for repo in result["items"]:
        full = repo["full_name"]
        branch = repo["default_branch"]
        if (repo.get("license") or {}).get("spdx_id") != "MIT" or repo.get("private") or repo.get("fork"):
            continue
        if not REPO.fullmatch(full) or not BRANCH.fullmatch(branch):
            continue
        if full in OFFICIAL + [OLD] or repo.get("language") not in {"JavaScript", "TypeScript", "HTML", None}:
            continue
        if full.lower().endswith("/crisp-game-lib") or "portable" in full.lower():
            continue
        other.pop(full, None)
        other[full] = branch
    state["repos"] = dict(list(other.items())[-180:])
    state["pages"][str(idx)] = page + 1 if page < 16 and len(result["items"]) == 60 else 1
    state.update(query=idx + 1, search_after=time.time() + 4 * 3600)


def retry(cache, exc, errors, source):
    count = cache.get("failures", 0) + 1
    cache.update(failures=count, retry=time.time() + 900 * 2 ** min(6, count - 1))
    errors.append(f"{source}: {type(exc).__name__}")


def candidates(client, state, repo, branch, errors):
    cache = state.setdefault("catalogs", {}).setdefault(repo, {})
    if cache.get("retry", 0) > time.time():
        return []
    if time.time() >= cache.get("refresh", 0):
        try:
            items = catalog(client, repo, branch)
            excluded = {x["sha"] for x in cache.get("items", []) if x.get("skip")}
            for item in items:
                if item["sha"] in excluded:
                    item["skip"] = True
            ttl = 12 if repo in OFFICIAL else 72
            cache.update(items=items, refresh=time.time() + ttl * 3600, failures=0)
        except RECOVERABLE as exc:
            retry(cache, exc, errors, repo)
            return []
    return cache["items"]


def queue(client, state, known, errors, limit):
    # Many third-party repositories include a full copy of the original demos.
    base = {g["slug"].lower() for g in known if g["source"] == OLD}
    old = []
    if state.get("initial") or not base:
        old = candidates(client, state, OLD, "main", errors)
        base.update(i["slug"].lower() for i in old)
    if state.get("initial"):
        ids = {g["id"] for g in known}
        old = [i for i in old if name(i) not in ids and not i.get("skip")]
        # Give a fresh install both engine versions without blocking new finds.
        yield from old[:min(3, limit // 3)]
    for repo in OFFICIAL:
        for item in candidates(client, state, repo, "main", errors):
            if item["slug"].lower() not in base:
                yield item
    try:
        search(client, state)
    except RECOVERABLE as exc:
        errors.append(f"search: {type(exc).__name__}")
        state["search_after"] = time.time() + 3600
    catalogs = state.setdefault("catalogs", {})
    # Check only a few previously unseen repositories per invocation.
    fresh = 0
    for repo, branch in state.get("repos", {}).items():
        if catalogs.get(repo, {}).get("refresh", 0) <= time.time():
            if fresh >= 3:
                continue
            fresh += 1
        for item in candidates(client, state, repo, branch, errors):
            if item["slug"].lower() not in base:
                yield item
    if state.get("initial"):
        yield from old


def scan(client, manifest, state, limit):
    known = read(client.root / "legacy.json", []) + manifest
    ids = {game["id"] for game in known}
    digests = {game.get("sha256") for game in known}
    added = []
    errors = []
    try:
        for item in queue(client, state, known, errors, limit):
            key, repo = name(item), item["repo"]
            if (key in ids or item.get("skip") or item.get("retry", 0) > time.time()
                    or (repo not in OFFICIAL and "aba-" + item["slug"].lower() in ids)):
                continue
            if not re.fullmatch(r"[a-z0-9_-]{1,64}", key) or not PATH.fullmatch(item["path"]):
                continue
            try:
                data = blob(client, repo, item["commit"], item)
                sha = hashlib.sha256(data).hexdigest()
                if sha in digests or not compatible(data.decode("utf-8-sig")):
                    item["skip"] = True
                    continue
            except RECOVERABLE as exc:
                retry(item, exc, errors, key)
                continue
            relative = f"games/{key}.js"
            save(client.root / relative, data)
            base = f"https://github.com/{repo}/blob/{item['commit']}/"
            manifest.append({"id": key, "slug": item["slug"], "source": repo, "url": base + item["path"],
                             "license": "MIT", "licenseUrl": base + item["license"], "file": relative,
                             "sha256": sha, "engine": "1.0.2" if repo == OLD else "1.1.1"})
            added.append(key)
            ids.add(key)
            digests.add(sha)
            if len(added) >= limit:
                break
    except Paused:
        pass
    return added, errors


def discover(root, limit, initial=False):
    (root / "games").mkdir(parents=True, exist_ok=True)
    status = root / "games" / ".discover.json"
    state = read(status, {})
    if state.get("schema") != 2:
        state = {"schema": 2, "initial": state.get("initial", False)}
    manifest = read(root / "sources.json", [])
    if initial:
        state["initial"] = True
    client = Client(root, state, limit)
    if shutil.disk_usage(root).free < 512 * 1024 * 1024:
        added, errors = [], ["low disk space"]
    else:
        added, errors = scan(client, manifest, state, limit)
    save(root / "sources.json", manifest)
    save(status, state)
    return {"added": len(added), "ids": added, "total": len(manifest), "errors": errors,
            "resume": state.get("resume", 0), "external": len(state.get("repos", {}))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=12)
    parser.add_argument("--initial", action="store_true", help="also queue the original 1.0.2 collection")
    args = parser.parse_args()
    if not 1 <= args.limit <= 200:
        parser.error("limit must be between 1 and 200")
    print(json.dumps(discover(args.data, args.limit, args.initial)))
