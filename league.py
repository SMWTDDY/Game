"""Automatic low-priority microgame league. See README.md for the CLI."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
from pathlib import Path
import os
import re
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
from urllib.request import urlopen

import quiet
import highlights
from board import publish

HERE = Path(__file__).resolve().parent
ENGINES = {
    "bundle.js": ("crisp-game-lib@1.0.2/docs/bundle.js", "369a482a5341968f66c8f3df31a8fbdf4e39b92aa49b536faaa11d12d10ce6d2"),
    "bundle-1.1.1.js": ("crisp-game-lib@1.1.1/docs/bundle.js", "3cb200a6e7d8f191562c8c5e91e9395fbe9098b4f335f2ee6233f03f0b4a25b1"),
    "clone.js": ("lodash.clonedeep@4.5.0/index.js", "43e8e3a411bc763300082c0cefe036ef344cd5fb840b6649d878338a3ec2bc02")
}
VISUAL = {"tappump", "udcave", "orbitman", "fromtwosides", "pakupaku"}
CLIPS = "游戏集锦"
PHASES = {"first": "新游戏", "hard": "攻关", "rotate": "轮换复测"}


def bootstrap(data):
    folder = data / "engine"
    folder.mkdir(exist_ok=True)
    for name, (package, sha) in ENGINES.items():
        target = folder/name
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == sha:
            continue
        with urlopen("https://unpkg.com/" + package, timeout=20) as response:
            raw = response.read(1024*1024)
        if hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError("Engine checksum mismatch")
        target.write_bytes(raw)


def dump(file, value):
    tmp = file.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, file)


def load(file, default=None):
    return json.loads(file.read_text("utf-8-sig")) if file.exists() else default


def catalog(data):
    games = {}
    for file in ("legacy.json", "sources.json"):
        for game in load(data/file, []):
            key = game["id"]
            if re.fullmatch("[a-zA-Z0-9_-]{1,96}", key) and game["license"] == "MIT":
                games.setdefault(key, game)
    return games


@contextmanager
def exclusive(data):
    import msvcrt
    with (data / ".lock").open("a+b") as f:
        if not f.tell():
            f.write(b"1")
            f.flush()
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise quiet.YieldNow("另一个任务正在运行")
        yield


def connect(data):
    db = sqlite3.connect(data/"history.db", timeout=5)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS runs(n INTEGER PRIMARY KEY, game TEXT, title TEXT,
        policy INT, ticks INT, score REAL, status TEXT, ts REAL, phase TEXT);
    CREATE INDEX IF NOT EXISTS games ON runs(game,n);
    CREATE TABLE IF NOT EXISTS clips(file TEXT PRIMARY KEY, game TEXT, kind TEXT,
        detail TEXT, ts REAL, run INT);
    CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, val TEXT);
    CREATE TABLE IF NOT EXISTS errors(game TEXT PRIMARY KEY, count INT, retry REAL, why TEXT);
    """)
    return db


def get(db, k, default=""):
    row = db.execute("SELECT val FROM meta WHERE key=?", (k,)).fetchone()
    return row[0] if row else default


def set_value(db, k, v):
    with db:
        db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, str(v)))


def snapshot(db):
    return {r["game"]: dict(r) for r in db.execute("""
        SELECT game, title, count(*) AS plays, max(ticks) AS best_ticks,
        max(score) AS best_score, max(n) AS recent, max(policy) AS last,
        max(status='win') AS won, max(status='cap') AS capped,
        max(CASE WHEN policy BETWEEN 0 AND 2 THEN ticks END) AS baseline
        FROM runs GROUP BY game""")}


def hardest(rows):
    # Scores have different units in different games. Compare survival, not points.
    return sorted((k for k,r in rows.items() if r["plays"] >= 3 and not r["won"]
                   and k not in ARCHIVED
                   and not r["capped"] and r["best_ticks"] >= 4),
                  key=lambda k: (rows[k]["best_ticks"], rows[k]["recent"]))


ARCHIVED = {"aba-"+s for s in ("balltour","bmath","graveler","tlaser")}


def schedule(games, rows, turn, banned):
    eligible = [k for k in games if k not in banned and k not in ARCHIVED]
    if not eligible:
        return
    new = [k for k in eligible if k not in rows]
    played = [k for k in eligible if k in rows]
    if new and (turn % 5 in (0, 1, 3) or not played):
        return new[0], "first"
    tough = hardest({k:rows[k] for k in played})
    if tough and turn % 5 != 4:
        # Concentrate on the leader and let the next challenges take turns.
        if turn % 5 == 2 or len(tough) == 1:
            return tough[0], "hard"
        return min(tough[:8], key=lambda k:rows[k]["recent"]), "hard"
    return min(played, key=lambda k:rows[k]["recent"]), "rotate"


def plan(game, row, capture):
    if not row:
        policies, length = [0, 1, 2], 900
    else:
        k = row["last"]+1
        policies = list(range(k, k+3))
        length = min(5400, max(1800, row["best_ticks"]+600))
        if ((game["slug"] in VISUAL and game["id"].startswith("aba-"))
                or (game["slug"] == "bridge" and game.get("source","").lower() == "mylesjpritchett/micro-arcade")):
            policies[-1] = -1
            length = min(14400, max(3600, row["best_ticks"]+1500))
    return [dict(policy=p, limit=length, capture=capture) for p in policies]


def space(output):
    return sum(p.stat().st_size for p in (output/CLIPS).glob("*.mp4")) < 2*1024**3 - 32*1024**2


def capacity(db, output):
    if not space(output):
        return "集锦已接近 2 GiB，腾出空间后恢复剪辑"
    count = db.execute("SELECT count(*) FROM clips WHERE ts>?", (time.time()-86400,)).fetchone()[0]
    return "" if count < 8 else "近 24 小时已剪 8 条，继续记分"


def record(db, data, game, result, job_dir, phase, capture):
    key = game["id"]
    title = str(result.get("title") or game["slug"]).strip()[:76] or game["slug"]
    row = db.execute("SELECT count(*) plays, max(ticks) best_ticks, max(score) best_score "
                     "FROM runs WHERE game=?", (key,)).fetchone()
    previous = {k:row[k] or 0 for k in row.keys()}
    recent = [r[0] for r in db.execute("SELECT ticks FROM runs WHERE game=? ORDER BY n DESC LIMIT 51", (key,))]
    picks = []
    with db:
        for i, run in enumerate(result["results"]):
            ticks, score, status = run["ticks"], run["score"], run["status"]
            previous["median_ticks"] = statistics.median(recent) if recent else 0
            choice = highlights.choose(run, previous)
            cur = db.execute("INSERT INTO runs VALUES(NULL,?,?,?,?,?,?,?,?)",
                             (key, title, run["policy"], ticks, score, status, time.time(), phase))
            if capture and choice and choice["priority"] >= 70 and run["frames"] == f"{i}.frames":
                duplicate = db.execute("SELECT 1 FROM clips WHERE game=? AND kind=? AND ts>? LIMIT 1",
                                       (key,choice["kind"],time.time()-21600)).fetchone()
                breakthrough = (choice["kind"] == "record" and previous["plays"] >= 3
                                and score >= max(previous["best_score"]*2, previous["best_score"]+10))
                if not duplicate or breakthrough:
                    picks.append(dict(game=dict(game, title=title), run=run, previous=previous.copy(),
                                      selection=choice, n=cur.lastrowid))
            recent.append(ticks)
            previous.update(plays=previous["plays"]+1, best_ticks=max(ticks,previous["best_ticks"]),
                            best_score=max(score,previous["best_score"]) if previous["plays"] else score)
        db.execute("DELETE FROM errors WHERE game=?", (key,))
    if picks:
        chosen = max(picks, key=lambda c:(c["selection"]["priority"],c["run"]["score"],c["run"]["ticks"]))
        chosen["file"] = f'{key}-{chosen["n"]:07d}-{chosen["selection"]["kind"]}.mp4'
        os.replace(job_dir/chosen["run"]["frames"], data/"pending.frames")
        dump(data/"pending.json", chosen)
    return len(picks)


def render_one(data, output):
    item = load(data/"pending.json")
    path = output/CLIPS/item["file"]
    if path.parent != output/CLIPS or path.suffix != ".mp4":
        raise ValueError("invalid clip path")
    if not path.exists():
        stage = output/CLIPS/".staging"
        stage.mkdir(exist_ok=True)
        # The parent can be interrupted mid-encode. Keep partial files private.
        for old in stage.glob("tmp*.mp4"):
            if old.is_file() and not old.is_symlink():
                old.unlink()
        highlights.render(item["game"], item["run"], item["previous"],
                          item["selection"], data/"pending.frames", stage/"encoded.mp4")
        os.replace(stage/"encoded.mp4",path)


def finish(db, data, output):
    info = data / "pending.json"
    item = load(info)
    if not item:
        return
    try:
        quiet.run_child([quiet.python(), HERE/"league.py", "_render", "--data", data,
                         "--output", output], data, output, 55)
        if not (output/CLIPS/item["file"]).is_file():
            raise RuntimeError("Missing encoded clip")
        with db:
            db.execute("INSERT OR IGNORE INTO clips VALUES(?,?,?,?,?,?)",
                       (item["file"], item["game"]["id"],item["selection"]["kind"],
                        item["selection"]["reason"],time.time(),item["n"]))
        set_value(db, "video_error", "")
    except quiet.YieldNow:
        raise  # Leave the frames in place. Retry this exact cut when idle.
    except Exception as e:
        set_value(db, "video_error", "剪辑失败 · "+type(e).__name__)
        item["retry"] = item.get("retry",0)+1
        if item["retry"] < 2:
            dump(info,item)
            return
    info.unlink(missing_ok=True)
    (data/"pending.frames").unlink(missing_ok=True)


def board(db, data, output, status):
    games, rows = catalog(data), snapshot(db)
    clips = [dict(r) for r in db.execute("SELECT * FROM clips ORDER BY ts DESC")
             if (output/CLIPS/r["file"]).is_file()]
    warnings = [capacity(db,output), get(db,"video_error"), get(db,"search_error")]
    failures = [dict(r) for r in db.execute("SELECT * FROM errors")]
    recent = [dict(r) for r in db.execute("SELECT * FROM runs ORDER BY n DESC LIMIT 9")]
    publish(output, status, games, rows, hardest(rows), clips, list(filter(None,warnings)),
            get(db, "search_time","待下次空闲"), failures, recent)


def discover(db, data, output):
    if float(get(db,"next_search",0)) > time.time():
        return
    board(db, data, output, "正在检索开源小游戏")
    try:
        before = len(catalog(data))
        quiet.run_child([quiet.python(),HERE/"discover.py","--data",data,"--limit","12",
                         "--initial"],data,output,70)
        report = json.loads((data/"worker.log").read_text("utf-8").strip().splitlines()[-1])
        new = len(catalog(data))-before
        set_value(db, "search_time", datetime.now().strftime("%m/%d %H:%M")+f" · 新增 {new} 款")
        set_value(db, "search_error", "部分来源暂不可用" if report["errors"] else "")
        interval = 3600 if report["errors"] or new >= 12 else 21600
        set_value(db,"next_search",max(time.time()+interval,report.get("resume",0)))
    except quiet.YieldNow:
        raise
    except Exception as e:
        set_value(db,"search_error","联网更新延后 · "+type(e).__name__)
        set_value(db,"next_search",time.time()+3600)


def batch(db, data, output, rounds):
    stop = time.monotonic()+155
    quiet.guard(data,output)
    if (data/"pending.json").exists():
        finish(db,data,output)
    discover(db,data,output)
    games = catalog(data)
    for _ in range(rounds):
        if time.monotonic() > stop:
            break
        quiet.guard(data,output)
        rows = snapshot(db)
        turn = int(get(db,"turn",0))
        banned = {r[0] for r in db.execute("SELECT game FROM errors WHERE retry>?",(time.time(),))}
        target = schedule(games, rows, turn, banned)
        if not target:
            return "等待新的兼容游戏或下一次重试"
        key, phase = target
        game = games[key]
        board(db,data,output,PHASES[phase]+" · "+game["slug"])
        capture = not capacity(db,output) and not (data/"pending.json").exists()
        last = db.execute("SELECT count FROM errors WHERE game=?", (key,)).fetchone()
        if last:
            capture = False
        try:
            with tempfile.TemporaryDirectory(dir=data, prefix="session-") as tmp:
                folder = Path(tmp)
                dump(folder/"job.json",dict(game=game, runs=plan(game,rows.get(key),capture),out=tmp))
                node = load(data/"runtime.local.json",{}).get("node","node")
                quiet.run_child([node,HERE/"player.cjs","--data",data,"--job",folder/"job.json"],
                                data,output,75)
                record(db,data,game,load(folder/"result.json"),folder,phase,capture)
        except quiet.YieldNow:
            raise
        except Exception as exc:
            count = last["count"]+1 if last else 1
            retry = time.time()+min(86400,900*(2**min(7,count-1)))
            with db:
                db.execute("INSERT OR REPLACE INTO errors VALUES(?,?,?,?)",
                           (key,count,retry,type(exc).__name__))
            continue
        set_value(db, "turn", turn+1)
        if capture and (data/"pending.json").exists():
            finish(db,data,output)
    return "本轮结束，等待下一轮"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["setup","once","status","pause","resume","_render"])
    parser.add_argument("--data", type=Path,default=HERE/"data")
    parser.add_argument("--output",type=Path,default=HERE/"outputs")
    parser.add_argument("--rounds",type=int,choices=range(1,7),default=4)
    args = parser.parse_args()
    data, output = args.data.resolve(), args.output.resolve()
    data.mkdir(parents=True,exist_ok=True)
    (output/CLIPS).mkdir(parents=True,exist_ok=True)
    if args.action == "_render":
        cfg = load(data/"runtime.local.json",{})
        if cfg.get("ffmpeg"):
            os.environ["FFMPEG"] = cfg["ffmpeg"]
        return render_one(data, output)
    if args.action == "setup":
        return bootstrap(data)
    flag = data/"paused"
    if args.action == "pause":
        flag.touch()
    if args.action == "resume":
        flag.unlink(missing_ok=True)
    try:
        with exclusive(data):
            db = connect(data)
            if args.action == "status":
                print(json.dumps(dict(total=len(catalog(data)), played=len(snapshot(db)),
                      runs=db.execute("SELECT count(*) FROM runs").fetchone()[0],
                      clips=db.execute("SELECT count(*) FROM clips").fetchone()[0],
                      paused=flag.exists(),status=get(db,"status")),ensure_ascii=False))
                return
            status = "已手动暂停" if flag.exists() else "已恢复，等待下一轮"
            if args.action == "once":
                quiet.low_priority()
                try:
                    status = batch(db,data,output,args.rounds)
                except quiet.YieldNow as e:
                    status = str(e)
            set_value(db,"status",status)
            board(db,data,output,status)
            db.close()
    except quiet.YieldNow as e:
        print(str(e))
    except Exception as exc:
        (data/"last-error.log").write_text(datetime.now().isoformat()+" "+repr(exc),encoding="utf-8")
        raise


if __name__=="__main__":
    main()
