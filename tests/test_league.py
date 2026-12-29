import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import league
import quiet


class LeagueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = league.connect(self.root)
        self.addCleanup(self.db.close)
        (self.root / league.CLIPS).mkdir()
        self.games = {key:dict(id=key,slug=key,license='MIT') for key in ('fast','slow','short','new')}
        for key,n in (('fast',80),('slow',128),('short',5)):
            results = [dict(policy=i,ticks=n,score=i,status='cap' if key=='short' else 'loss') for i in range(3)]
            league.record(self.db,self.root,self.games[key],dict(title=key,results=results),self.root,'first',False)
        self.rows = league.snapshot(self.db)

    def test_queue_and_hardest(self):
        self.assertEqual(league.schedule(self.games,self.rows,0,set()), ('new','first'))
        self.assertEqual(league.schedule(self.games,self.rows,2,set()), ('fast','hard'))
        self.assertEqual(league.schedule(self.games,self.rows,2,{'fast'}), ('slow','hard'))
        self.assertEqual(league.schedule(self.games,self.rows,4,set()), ('fast','rotate'))
        self.assertEqual(league.hardest(self.rows), ['fast','slow'])
        self.assertEqual([r['policy'] for r in league.plan(self.games['fast'],self.rows['fast'],True)], [3,4,5])

    def test_atomic_clip_retry(self):
        run=dict(policy=6,score=22,ticks=112,status='loss',frames='0.frames',fps=30)
        (self.root/'0.frames').write_bytes(b'dummy')
        league.record(self.db,self.root,self.games['fast'],dict(title='A',results=[run]),self.root,'hard',True)
        info = self.root/'pending.json'
        self.assertEqual(league.load(info)['previous']['best_score'],2)
        with patch.object(quiet,'run_child',side_effect=quiet.YieldNow('activity')):
            with self.assertRaises(quiet.YieldNow):
                league.finish(self.db,self.root,self.root)
        self.assertTrue(info.exists())
        self.assertTrue((self.root/'pending.frames').is_file())
        self.assertEqual(league.snapshot(self.db)['fast']['best_score'],22)

    def test_pause_and_activity(self):
        with patch.object(quiet,'idle_seconds',return_value=0):
            with self.assertRaisesRegex(quiet.YieldNow, '键鼠'):
                quiet.guard(self.root,self.root)
        (self.root/'paused').touch()
        with self.assertRaisesRegex(quiet.YieldNow, '暂停'):
            quiet.guard(self.root,self.root)

    def test_report_escapes_titles(self):
        self.db.execute("UPDATE runs SET title='<img src=x>'")
        self.db.commit()
        league.board(self.db,self.root,self.root,'ok')
        page=(self.root/'小游戏后台.html').read_text('utf-8')
        self.assertNotIn('<img src=x>',page)
        self.assertIn('&lt;img src=x&gt;',page)

    def test_ignore_bad_ids(self):
        (self.root/'sources.json').write_text(json.dumps([{'id':'../outside','license':'MIT'}]))
        self.assertEqual(league.catalog(self.root),{})


if __name__ == '__main__':
    unittest.main()
