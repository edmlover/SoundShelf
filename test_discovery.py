"""Tiny deterministic retrieval checks. Model prompts stand in for file vectors."""
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
import catalog
import discovery as d
import semantic_text


class Retrieval(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        with patch.object(catalog,'DATA',base):
            self.db = catalog.connect()
        self.addCleanup(self.db.close)
        self.root = base/'online'
        self.root.mkdir()
        offline = base/'offline'
        for folder in [self.root,offline]:
            self.db.execute("INSERT INTO roots VALUES(?,?,0)",(str(folder),catalog.FX))
        self.names = ['A.wav','B.wav','GlassShatter.wav','Metal_Glass.wav','标签.wav','offline.wav','gone.wav','small.wav']
        self.paths = {}
        for i,name in enumerate(self.names,1):
            root = offline if i==6 else self.root
            f = root/name
            stamp=0
            if root.is_dir():
                f.touch()
                stamp=f.stat().st_mtime_ns
            self.paths[i]=str(f)
            self.db.execute("""INSERT INTO files(id,path,name,root,pack,cat,mat,tags,stamp,size,state,missing)
                 VALUES(?,?,?,?,'Pack','','',?,?,0,?,?)""",
                 (i,str(f),name,str(root),'mytag' if i==5 else '',stamp,int(i!=3),int(i==7)))
        bank=semantic_text._bank('clap')
        for i in (1,2,4,6,7):
            key='0木头' if i==2 else '0玻璃'
            self.db.execute("INSERT INTO vectors VALUES(?,?)",(i,bank[key].astype('f2').tobytes()))
        for i in [1,2,8]:
            self.db.execute("""INSERT INTO model_vectors SELECT id,'small',stamp+?,? FROM files WHERE id=?""",
                 (int(i==2),semantic_text._bank('small')['0玻璃'].astype('f2').tobytes(),i))
        self.db.commit()
        self.db.execute('PRAGMA query_only=on')
        self.no_encode=Mock(side_effect=AssertionError('unexpected audio read'))

    def run_query(self, model='clap', **p):
        return d.search(self.db,dict(p,model=model),self.no_encode)

    def test_all_query_banks(self):
        for model in ('clap',*d.TIERS):
            q=d.intent('清脆的玻璃碎裂，不要金属',model)
            self.assertIn('玻璃碎裂',q['concepts'])
            self.assertAlmostEqual(np.linalg.norm(q['vector']),1,places=5)
            self.assertEqual(q['vector'].shape,semantic_text._bank(model)['0玻璃'].shape)
            self.assertFalse(np.allclose(d.intent('玻璃轻碰',model)['vector'],d.intent('玻璃碎裂',model)['vector']))

    def test_text_audio_and_exclusion(self):
        data=self.run_query(text='玻璃 不要金属')
        self.assertEqual((data['total'],data['analyzed']),(6,3))
        hits={r['id']:r['source'] for r in data['rows']}
        self.assertEqual(hits[1],'audio')
        self.assertEqual(hits[3],'index')
        self.assertFalse({4,6,7} & hits.keys())
        self.assertEqual([r['id'] for r in self.run_query(text='mytag')['rows']],[5])
        self.assertEqual(self.run_query(text='xyznomatch')['rows'],[])

    def test_no_cross_model_or_stale_refs(self):
        # Both models use 512 dimensions. A dimension check alone cannot separate them.
        for model, expected in [('small',{8}), ('clap',{2,4}), ('xxs',set())]:
            data=self.run_query(model,path=self.paths[1])
            self.assertEqual({r['id'] for r in data['rows']},expected)
            if expected:self.assertTrue(data['cached'])
        data=self.run_query(path=self.paths[1],text='不要金属')
        self.assertEqual([r['id'] for r in data['rows']],[2])

    def test_changed_reference_only_triggers_encoding(self):
        Path(self.paths[1]).write_bytes(b'changed')
        fn=Mock(return_value=(semantic_text._bank('clap')['0木头'],False))
        r=d.search(self.db,dict(model='clap',path=self.paths[1]),fn)
        self.assertTrue(fn.called)
        self.assertEqual(r['rows'][0]['id'],2)
        self.assertNotIn(1,[x['id'] for x in r['rows']])

    def test_empty_and_cancel(self):
        for p in (dict(text=''),dict(text='不要玻璃'),dict(text='a'*201)):
            with self.assertRaises(ValueError):
                self.run_query(**p)
        with self.assertRaises(InterruptedError):
            d.search(self.db,{'model':'clap','text':'玻璃'},self.no_encode,lambda:True)


if __name__=='__main__':
    unittest.main()
