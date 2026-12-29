"""Pick a genuine moment from one game run and edit a silent vertical replay."""
from __future__ import annotations

import base64
import io
import os
import shutil
import subprocess
import tempfile
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HZ, FPS = 60, 30
WIDTH, HEIGHT = 720, 1280


def _num(value):
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _beats_score(run, history):
    return history.get("plays", 0) > 0 and run["score"] > history.get("best_score", 0)


def _marks(run):
    # The original recorder counted from zero. The current player counts steps.
    base = run.get("tick_base", 0)
    return [(t - base, s) for t, s in run.get("milestones", [])]


def choose(run: dict, previous: dict) -> dict | None:
    """All times are zero-based 60 Hz game ticks. Compare only with earlier plays."""
    ticks, score, status = run["ticks"], run["score"], run["status"]
    end, marks = ticks - 1, _marks(run)
    best = previous.get("best_score", 0)
    longest = previous.get("best_ticks", 0)

    def pick(kind, reason, priority, at=end):
        return dict(kind=kind, at=max(0, min(end, int(at))), reason=reason, priority=priority)

    if ticks <= 0 or status not in ("loss", "cap", "win"):
        return None
    if status == "win":
        return pick("win", "成功通关", 100)
    if _beats_score(run, previous):
        at = next((t for t, s in marks if s > best), end)
        gain = score - best
        return pick("record", f"比上次最高分多了 {_num(gain)} 分",
                    min(98, 80 + 40 * gain / max(1, abs(best))), at)
    if previous.get("plays", 0) and longest > 0 and ticks > longest:
        return pick("record", f"比上次多撑了 {(ticks - longest) / HZ:.2f} 秒",
                    min(89, 70 + 35 * (ticks - longest) / longest), longest)
    if status != "loss" or ticks < 24:
        return None
    if best > 0 and 0.94 * best <= score < best:
        return pick("fail", f"差 {_num(best - score)} 分就追平了", 92)
    if longest >= 5 * HZ and 0 < longest - ticks <= HZ:
        return pick("fail", f"差 {(longest - ticks) / HZ:.2f} 秒就追平了", 88)
    if ticks <= 3 * HZ:
        return pick("fail", f"只撑了 {ticks / HZ:.2f} 秒", 82 if score > 0 else 59)
    before = next((s for t, s in reversed(marks) if t < ticks - HZ), 0)
    if score > before and score - before >= max(1, abs(score) * 0.18):
        return pick("fail", f"最后一秒拿了 {_num(score - before)} 分", 76)
    median = previous.get("median_ticks", 0)
    if median >= 10 * HZ and ticks < 0.25 * median:
        return pick("fail", f"这次只撑了 {ticks / HZ:.2f} 秒", 63)
    return None


def _plan(end, at, base=0):
    """Normal speed, slow motion around the event, optional jump, freeze."""
    start = max(0, at - 5 * HZ)
    slow = at - (60 if at < 180 else 36)
    jump = end - at > 36 + 2 * HZ
    # Sample on the recorded parity, so the first score over a record
    # never appears on an image from before the event.
    start += (base - start) % 2
    for tick in range(start, end, 2):
        if tick < slow:
            yield tick, "live", 1
        elif not jump or tick < at + 36:
            yield tick, "slow", 3 if at < 180 else 2
        elif tick >= end - 2 * HZ:
            yield tick, "jump", 1
    yield end, "end", 45


def _frames(path, plan, fps):
    # Only keep the current encoded line in memory, even for very long runs.
    index = -1
    with Path(path).open("rb") as stream:
        for tick, phase, copies in plan:
            wanted = tick * fps // HZ
            while index < wanted:
                line = stream.readline(8 * 1024 * 1024)
                if not line:
                    raise ValueError("Incomplete replay")
                index += 1
            if phase == "end":  # A between-sample game over can add one extra PNG.
                line = stream.readline(8 * 1024 * 1024).strip() or line
            with Image.open(io.BytesIO(base64.b64decode(line)), formats=["PNG"]) as im:
                if max(im.size) > 2048:
                    raise ValueError("Unexpected game resolution")
                yield tick, phase, copies, im.convert("RGB")


@lru_cache(maxsize=128)
def _font(size, mono=False):
    custom = os.getenv("ARCADE_FONT")
    candidates = (["consolab.ttf", "DejaVuSansMono-Bold.ttf", "Menlo.ttc"] if mono else []) + [
        custom, "msyhbd.ttc", "NotoSansCJK-Bold.ttc", "NotoSansSC-Bold.ttf",
        "PingFang.ttc", "WenQuanYiZenHei.ttf", "simhei.ttf"]
    for name in candidates:
        if name:
            try:
                return ImageFont.truetype(name, size)
            except OSError:
                continue
    raise OSError("Set ARCADE_FONT to the path of a Chinese TTF/OTF/TTC font.")


def _label(draw, pos, text, size, color, width, right=False, mono=False):
    text = " ".join(str(text).split())[:100]
    font = _font(size, mono)
    while size > 20 and font.getlength(text) > width:
        size -= 2
        font = _font(size, mono)
    if font.getlength(text) > width:
        while text and font.getlength(text + "…") > width:
            text = text[:-1]
        text += "…"
    draw.text(pos, text, color, font=font, anchor="rm" if right else "lm")


def _clock(ticks):
    minutes, seconds = divmod(ticks / HZ, 60)
    return f"{int(minutes):02d}:{seconds:05.2f}"


def _headlines(run, history, choice):
    reason = choice["reason"]
    if choice["kind"] == "record":
        if _beats_score(run, history):
            return (f"能超过 {_num(history.get('best_score', 0))} 分吗？", "刷新最高分", reason)
        return (f"能撑过 {history['best_ticks'] / HZ:.2f} 秒吗？", "刷新生存纪录", reason)
    if choice["kind"] == "win":
        return "这次能过关吗？", "成功通关", f"本局用时 {run['ticks'] / HZ:.2f} 秒"
    if run["ticks"] <= 3 * HZ:
        return "这局能撑几秒？", "开局就翻车", reason
    return "最后一秒发生了什么？", "翻车现场", reason


def _compose(game, run, history, choice, frames):
    fail = choice["kind"] == "fail"
    ink, dim = "#f5f6fb", "#a6b0c4"
    accent = "#ff916d" if fail else "#68f2c2"
    base = Image.new("RGB", (WIDTH, HEIGHT), "#10131c")
    pen = ImageDraw.Draw(base)
    # A pixel play button and two precision marks, kept off the actual game.
    for i, w in enumerate([1, 2, 3, 4, 3, 2, 1]):
        pen.rectangle((60, 58 + i * 6, 59 + w * 7, 63 + i * 6), accent)
    _label(pen, (104, 78), "AI 挑战", 30, ink, 140)
    title = game.get("title") or game["id"]
    _label(pen, (660, 78), title, 34, accent, 395, right=True)
    pen.line((60, 124, 660, 124), "#32394b", 2)
    for x, box in ((51, 1), (668, -1)):
        for y, step in ((291, 1), (908, -1)):
            pen.line((x + 26 * box, y, x, y, x, y + step * 26), accent, 3)
    pen.rectangle((60, 300, 659, 899), "#080a11")
    _label(pen, (60, 970), "得分", 25, dim, 140)
    _label(pen, (660, 970), "本局用时", 25, dim, 240, right=True)
    pen.rectangle((60, 1099, 659, 1105), "#303747")
    source = game.get("source") or game["id"]
    _label(pen, (60, 1217), source, 22, dim, 375)
    policy = f"策略 {run['policy']}" if "policy" in run else run.get("bot", "")
    _label(pen, (660, 1217), policy, 22, dim, 209, True)

    marks = _marks(run)
    times = [m[0] for m in marks]
    at = choice["at"]
    intro, headline, reason = _headlines(run, history, choice)
    start = max(0, at - 5 * HZ)
    ending = {"cap": "达到试玩时限", "loss": "本局结束", "win": "通关"}[run["status"]]
    for tick, phase, copies, image in frames:
        finished = phase == "end"
        title = headline if tick >= at else intro
        caption = reason if finished else "实况回放"
        if not finished and tick >= at:
            caption = "越过了此前的纪录线"
        if phase == "jump":
            caption = "快进到本局最后 2 秒"
        badge = {"end": ending, "jump": "尾声", "live": "原速",
                 "slow": f"慢放  1/{copies}×"}[phase]
        frame = base.copy()
        d = ImageDraw.Draw(frame)
        _label(d, (60, 192), title, 54, ink, 600)
        _label(d, (60, 254), caption, 28, accent, 600)
        scale = min(600 / image.width, 600 / image.height)
        size = (round(image.width * scale), round(image.height * scale))
        canvas = image.resize(size, Image.Resampling.NEAREST)
        frame.paste(canvas, ((WIDTH - canvas.width) // 2, 600 - canvas.height // 2))
        idx = bisect_right(times, tick) - 1
        value = run["score"] if finished else marks[idx][1] if idx >= 0 else 0
        _label(d, (60, 1034), _num(value), 64, ink, 303, mono=True)
        _label(d, (660, 1034), _clock(tick + 1), 55, ink, 281, True, True)
        fraction = (tick + 1 - start) / (run["ticks"] - start)
        d.rectangle((60, 1099, 60 + round(599 * fraction), 1105), accent)
        _label(d, (60, 1155), badge, 26, accent, 300)
        if history.get("plays"):
            old = (f"此前最长 {history.get('best_ticks', 0) / HZ:.2f} 秒"
                   if choice["kind"] == "record" and not _beats_score(run, history)
                   else f"此前最高 {_num(history.get('best_score', 0))} 分")
            _label(d, (660, 1155), old, 25, dim, 325, True)
        raw = frame.tobytes()
        for _ in range(copies):
            yield raw


def render(game: dict, run: dict, previous: dict, selection: dict,
           frames_path: Path, output: Path) -> None:
    """Write a 720 × 1280, 30 fps H.264 MP4. No desktop capture or audio input."""
    fps = int(run.get("fps", FPS))
    if fps != FPS:
        raise ValueError("Expected every other 60 Hz game frame (30 fps)")
    plan = _plan(run["ticks"] - 1, selection["at"], run.get("tick_base", 0))
    frames = _frames(frames_path, plan, fps)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    encoder = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    if not encoder:
        raise FileNotFoundError("ffmpeg")
    fd, temp = tempfile.mkstemp(dir=output.parent, suffix=".mp4")
    os.close(fd)
    cmd = [encoder, "-nostdin", "-loglevel", "error", "-filter_threads", "1",
           "-threads", "1", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "pipe:0",
           "-an", "-c:v", "libx264", "-preset", "ultrafast", "-threads", "1",
           "-pix_fmt", "yuv420p", "-crf", "16", "-movflags", "+faststart", "-y", temp]
    if os.name != "nt" and shutil.which("nice"):
        cmd = ["nice", "-n", "15"] + cmd
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "IDLE_PRIORITY_CLASS", 0)
    try:
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=flags) as proc:
            with proc.stdin as pipe:
                for frame in _compose(game, run, previous, selection, frames):
                    pipe.write(frame)
            if proc.wait():
                raise subprocess.CalledProcessError(proc.returncode, cmd)
        os.replace(temp, output)
    finally:
        frames.close()
        Path(temp).unlink(missing_ok=True)
