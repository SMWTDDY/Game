import base64
import io
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from highlights import _frames, _plan, choose


class HighlightTest(unittest.TestCase):
    history = {"plays": 6, "best_score": 100, "best_ticks": 800, "median_ticks": 450}
    sample = {"ticks": 600, "score": 40, "status": "loss", "milestones": [[30, 40]]}

    def test_ordinary_loss_and_tied_cap_are_not_highlights(self):
        self.assertIsNone(choose(self.sample, self.history))
        cap = dict(self.sample, status="cap", ticks=800, score=100)
        self.assertIsNone(choose(cap, {}))
        self.assertIsNone(choose(cap, self.history))

    def test_score_first_crossing_and_capture_clock(self):
        run = dict(self.sample, status="cap", score=130, milestones=[[50, 100], [91, 110], [250, 130]])
        choice = choose(run, self.history)
        self.assertEqual((choice["kind"], choice["at"]), ("record", 91))
        choice = choose(dict(run, tick_base=1), self.history)
        self.assertEqual((choice["kind"], choice["at"]), ("record", 90))

    def test_survival_cap_not_win(self):
        run = dict(self.sample, status="cap", ticks=850)
        choice = choose(run, self.history)
        self.assertEqual((choice["kind"], choice["at"]), ("record", 800))
        self.assertEqual(choose(dict(run, status="win"), {})["kind"], "win")
        self.assertIsNone(choose(dict(run, status="rewind"), self.history))

    def test_cliffhanger_and_fast_exit(self):
        for run in (dict(self.sample, score=99), dict(self.sample, ticks=125),
                    dict(self.sample, milestones=[[30, 10], [595, 40]])):
            self.assertEqual(choose(run, self.history)["kind"], "fail")
        self.assertIsNone(choose(dict(self.sample, ticks=15), self.history))

    def test_recording_alignment_and_final_frame(self):
        def png(tick):
            buf = io.BytesIO()
            Image.new("RGB", (8, 4), (tick, 1, 2)).save(buf, "PNG")
            return base64.b64encode(buf.getvalue())

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.frames"
            for base in (0, 1):
                for end in (14, 15):
                    samples = list(range(base, end, 2)) + [end]
                    path.write_bytes(b"\n".join(map(png, samples)))
                    plan = _plan(end, 5, base)
                    seen = []
                    for tick, phase, copies, im in _frames(path, plan, 30):
                        self.assertEqual(im.getpixel((0, 0))[0], tick)
                        seen.append(tick)
                    self.assertEqual(seen, samples)
                    self.assertEqual((phase, copies), ("end", 45))

    def test_long_run_is_cut_to_event_and_finish(self):
        for base in (0, 1):
            plan = list(_plan(11555, 5501, base))
            self.assertLess(sum(n for _, _, n in plan), 30 * 12)
            self.assertEqual(plan[-1], (11555, "end", 45))
            self.assertTrue(all(t % 2 == base for t, _, _ in plan[:-1]))
            self.assertEqual({p for _, p, _ in plan}, {"live", "slow", "jump", "end"})


if __name__ == "__main__":
    unittest.main()
