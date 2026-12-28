"""Temporary database and test signals only."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
import threading
from unittest.mock import patch

import numpy as np
import soundfile as sf
import catalog
import library
import tasks
import music_store as ms
from test_rhythm29 import pulses
from test_key29 import tones


def seed(db, root):
    root.mkdir()
    sf.write(root / "01 Click grid.wav", pulses(120, rate=48000), 48000)
    sf.write(root / "02 Chord.wav", tones(60,64,67), 22050)
    sf.write(root / "03 Impulse.wav", np.r_[1., np.zeros(4000)], 22050)
    sf.write(root / "04 Silence.wav", np.zeros(4000), 22050)
    catalog.register(db,root,catalog.MUSIC,0)
    catalog.scan(db,str(root),catalog.MUSIC,0)


class MusicStore(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        data=self.base/'qa-data'
        for module,attr,value in ((catalog,'DATA',data),(library,'DATA',data),(library,'STORE',data/'Backups')):
            h=patch.object(module,attr,value)
            h.start()
            self.addCleanup(h.stop)
        self.db=catalog.connect()
        self.addCleanup(self.db.close)
        tasks.init(self.db)
        self.root=self.base/'Signals'
        seed(self.db,self.root)
        self.rows=self.db.execute("SELECT * FROM files ORDER BY name").fetchall()
        self.row=self.rows[0]

    def process(self, row):
        return ms.save(self.db,row,report=ms.analyze(row,lambda:False))

    def test_originals(self):
        rows=[self.process(r) for r in self.rows]
        self.assertEqual(rows[0]['bpm'],120)
        self.assertEqual(rows[0]['form'],'loop')
        self.assertEqual(rows[1]['key'],'C major')
        self.assertEqual(rows[2]['form'],'oneshot')
        self.assertEqual(rows[3]['auto'],dict(bpm=None,form=None,key=None))
        self.assertEqual(self.db.execute("SELECT sum(state) FROM files").fetchone()[0],0)

    def test_filters_and_reset(self):
        def ids(**values):
            cond,args=['missing=0'],[]
            ms.add_filters(json.dumps(values),cond,args)
            return [r[0] for r in self.db.execute("SELECT id FROM files WHERE "+" AND ".join(cond),args)]
        self.process(self.row)
        self.assertEqual(len(ids(state='todo')),3)
        ms.save(self.db,self.row,dict(bpm=60,key='D# minor',form=None))
        result=self.process(self.row)
        self.assertEqual(result['auto']['bpm'],120)
        self.assertIsNone(result['form'])
        self.assertEqual(ids(form='loop'),[])
        self.assertEqual(ids(min=60,max=61,key='D# minor',state='manual'),[self.row['id']])
        ms.save(self.db,self.row,{})
        self.assertEqual(ids(min=120,state='done',form='loop'),[self.row['id']])
        self.assertEqual(ids(state='manual'),[])

    def test_cancel_changed_and_validation(self):
        with self.assertRaises(InterruptedError):ms.analyze(self.row,lambda:True)
        for bad in [dict(bpm=19),dict(key='C nonsense'),dict(form='one'),dict(bpm=float('nan'))]:
            with self.assertRaises(ValueError):ms.save(self.db,self.row,bad)
        self.process(self.row)
        os.utime(self.row['path'],(1200000000,1200000000))
        with self.assertRaises(ValueError):ms.save(self.db,self.row,dict(bpm=130))
        catalog.scan(self.db,str(self.root),catalog.MUSIC,0)
        self.assertFalse(self.db.execute("SELECT 1 FROM music_reports").fetchone())

    def test_queue_cancel_resume_pending(self):
        import engine
        events=[]
        reached=threading.Event()
        resume=threading.Event()
        def send(**event):
            events.append(event)
            if event["event"]=="musicResult" and not reached.is_set():
                reached.set()
                resume.wait(4)
        queue=tasks.TaskQueue(send,engine.filters,engine.item)
        self.addCleanup(queue.shutdown)
        self.addCleanup(resume.set)
        job=dict(type="music",scope={"kind":catalog.MUSIC})
        run=queue.submit(job)
        self.assertTrue(reached.wait(5))
        self.assertTrue(queue.submit(job)["duplicate"])
        queue.control("pause",run["id"])
        self.assertEqual(events[-1]["state"],"paused")
        queue.control("resume",run["id"])
        queue.control("cancel",run["id"])
        resume.set()
        queue.pool.submit(lambda:None).result(timeout=5)
        self.assertEqual(events[-1]["state"],"stopped")
        self.assertEqual(ms.pending(self.db,engine.filters,{},True),3)
        queue.submit(job)
        queue.pool.submit(lambda:None).result(timeout=5)
        self.assertEqual((events[-1]["state"],events[-1]["done"]),("done",3))
        self.assertEqual(self.db.execute("SELECT count(*) FROM analysis_log").fetchone()[0],4)

    def test_bad_file_isolated(self):
        import engine
        events=[]
        queue=tasks.TaskQueue(lambda **event:events.append(event),engine.filters,engine.item)
        self.addCleanup(queue.shutdown)
        Path(self.row["path"]).write_bytes(b"not audio")
        run=queue.submit(dict(type="music",paths=[r["path"] for r in self.rows[:2]]))
        queue.pool.submit(lambda:None).result(timeout=5)
        self.assertEqual(events[-1]["state"],"partial")
        log=queue.history(self.db,dict(id=run["id"],errors=True))
        self.assertEqual(len(log["items"]),1)
        self.assertEqual(log["items"][0]["model"],"music")
        self.assertEqual(ms.info(self.db,self.rows[1])["key"],"C major")

    def test_relink(self):
        self.process(self.row)
        ms.save(self.db,self.row,dict(bpm=60))
        target=self.base/'New'
        shutil.copytree(self.root,target)
        os.utime(target/self.row['name'],(1200000000,1200000000))
        args=dict(old=str(self.root),new=str(target),state=dict(basket=[],open=[],recent=[]),verify=True)
        preview=library.relocate(self.db,args)
        library.relocate(self.db,dict(args,token=preview['token']))
        new=self.db.execute('SELECT * FROM files WHERE id=?',(self.row['id'],)).fetchone()
        data=ms.info(self.db,new)
        self.assertEqual((data['bpm'],data['auto']['bpm']),(60,120))

if __name__ == "__main__":
    unittest.main()
