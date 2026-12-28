"""Preference checks on tiny, isolated SQLite catalogs, without opening any audio."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import catalog
import preference as p


def axis(i, model="clap"):
    v = np.zeros(p.bank(model)[0].size, dtype="<f2")
    v[i] = 1.
    return v.tobytes()


class TestPreferences(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        with patch.object(catalog, "DATA", self.base):
            self.db = catalog.connect()
        self.addCleanup(self.db.close)
        self.db.execute("INSERT INTO roots(path) VALUES (?)", (str(self.base),))
        self.db.execute("INSERT INTO roots(path) VALUES (?)", (str(self.base/"away"),))

    def add(self, i, rating=0, vote=0, plays=0, baskets=0, drags=0,
            kind=catalog.FX, cat="", mat="", pack="", tags="", offline=False,
            missing=0, blob=None, model="clap", stamp=5, warning=""):
        root = self.base/"away" if offline else self.base
        self.db.execute("""INSERT INTO files(id,root,name,path,kind,cat,mat,pack,tags,state,stamp,
            rating,missing,warning,analysis_model) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (i,str(root),f"{i}.wav",str(root/f"{i}.wav"),kind,cat,mat,pack,tags,int(bool(blob)),5,
             rating,missing,warning,model))
        if any([vote,plays,baskets,drags]):
            self.db.execute("INSERT INTO preferences(fid,vote,plays,baskets,drags) VALUES (?,?,?,?,?)",
                            (i,vote,plays,baskets,drags))
        if blob:
            if model=="clap":
                self.db.execute("INSERT INTO vectors(id,v) VALUES (?,?)",(i,blob))
            else:
                self.db.execute("INSERT INTO model_vectors(fid,model,stamp,v) VALUES (?,?,?,?)",
                                (i,model,stamp,blob))

    def query(self, **opts):
        self.db.execute("PRAGMA query_only=ON")
        try:
            result = p.recommend(self.db, opts)
            json.dumps(result, allow_nan=False)
            return result
        finally:
            self.db.execute("PRAGMA query_only=OFF")

    def test_cold_group_diversity_and_offline(self):
        self.add(1, pack="A")
        self.add(2, pack="A")
        self.add(3, pack="B")
        self.add(4, missing=1, rating=5)
        self.add(5, offline=True, vote=1)
        self.add(6, offline=True)
        for model in ("clap",*p.TIERS):
            data = self.query(model=model)
            self.assertEqual((data["total"],data["positive"],data["negative"]),(3,0,0))
            self.assertEqual([r["id"] for r in data["rows"]],[1,3,2])
            for r in data["rows"]:
                self.assertEqual((r["affinity"],r["basis"]),(None,"cold"))

    def test_manual_votes_override_star_and_quality_is_independent(self):
        self.add(1, rating=1, vote=1, mat="木头", blob=axis(0))
        self.add(2, rating=5, vote=-1, mat="玻璃", blob=axis(1))
        self.add(3, mat="木头", blob=axis(0), warning="疑似削波")
        self.add(4, mat="木头", blob=axis(0))
        self.add(5, mat="玻璃", blob=axis(1))
        data = self.query()
        self.assertEqual((data["positive"],data["negative"],data["vectors"]),(1,1,1))
        a,b,c = data["rows"]
        self.assertEqual([a["id"],b["id"],c["id"]],[3,4,5])
        self.assertEqual(a["basis"],"both")
        self.assertEqual(a["affinity"],b["affinity"])
        self.assertTrue(any("木头" in s for s in a["reasons"]))
        self.assertIsNone(c["affinity"])

    def test_scenes_and_manual_corrections(self):
        self.add(1, rating=4, cat="人声", mat="玻璃", tags="warm")
        self.add(2, rating=2)
        self.add(3, kind=catalog.MUSIC, cat="人声", tags="warm")
        self.add(4, cat="人声", mat="玻璃", tags="wArM，crisp")
        self.add(5, mat="木头")
        self.db.execute("UPDATE files SET fixed='木头' WHERE id=1")
        data = self.query()
        results = {r["id"]:r for r in data["rows"]}
        self.assertEqual(results[3]["basis"],"cold")
        self.assertEqual(results[4]["basis"],"index")
        self.assertTrue(any("warm" in x for x in results[4]["reasons"]))
        self.assertTrue(any("木头" in x for x in results[5]["reasons"]))
        self.assertEqual(self.query(scene="fx")["total"],2)
        music = self.query(scene="music")
        self.assertEqual((music["total"],music["positive"],music["negative"]),(1,0,0))

    def test_optional_behavior_is_weak_and_capped(self):
        self.add(1, plays=2)
        self.add(2, plays=3, cat="机械")
        self.add(3, baskets=1, cat="交通")
        self.add(4, drags=999, cat="风雨")
        self.add(5, rating=3, drags=4)
        self.add(6, rating=5, cat="水流")
        for i,cat in enumerate(("机械","交通","风雨","水流"),7):
            self.add(i,cat=cat)
        passive = self.query()
        active = self.query(behavior=True)
        self.assertEqual((passive["positive"],passive["implicit"],passive["total"]),(1,0,9))
        self.assertEqual((active["positive"],active["implicit"],active["total"]),(4,3,6))
        self.assertEqual(active["rows"][0]["id"],10)
        self.assertEqual({r["id"] for r in active["rows"]},{1,5,7,8,9,10})

    def test_same_dimension_different_model_stale_and_corrupt(self):
        self.add(1, rating=5, model="small", blob=axis(0))
        self.add(2, blob=axis(0))
        self.add(3, model="small", blob=axis(0), stamp=4)
        self.add(4, model="small", blob=axis(0))
        self.add(5, model="small", blob=b'x')
        self.add(6, model="small", blob=np.full(512,np.nan,dtype="<f2").tobytes())
        self.assertEqual(self.query()["vectors"],0)
        rows = self.query(model="small")["rows"]
        self.assertEqual((rows[0]["id"],rows[0]["basis"]),(4,"audio"))
        self.assertTrue(all(r["basis"]=="cold" for r in rows[1:]))

    def test_negative_only_and_cancellation(self):
        self.add(1, rating=2, cat="机械")
        self.add(2, cat="机械")
        self.add(3, cat="魔法")
        events=[]
        data=p.recommend(self.db,{},progress=lambda done,total:events.append((done,total)))
        self.assertEqual(events[-1],(3,3))
        self.assertEqual(data["rows"][0]["id"],3)
        self.assertTrue(all(r["affinity"] is None for r in data["rows"]))
        with self.assertRaises(InterruptedError):
            p.recommend(self.db,{},cancelled=lambda:True)
        with self.assertRaises(ValueError):
            self.query(scene="no")
        with self.assertRaises(ValueError):
            self.query(model="no")


if __name__ == "__main__":
    unittest.main()
