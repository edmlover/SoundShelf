"""Isolated catalog and existing short SFX. Exercise persistence, privacy and migration."""
from pathlib import Path
import tempfile
import unittest
import os
import shutil
import sqlite3
from unittest.mock import patch

import catalog
import library
import personal_store as ps
import preference
import tasks

CLIP=next((Path(__file__).parent/'desktop/qa-data/Clips').glob('Destr Glass*.wav'), None)
UI={'basket':[],'open':[],'recent':[]}


@unittest.skipUnless(CLIP, "Local audio fixture unavailable")
class Store(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name).resolve()
        data=self.base/'qa-data'
        for module,attr,value in ((catalog,'DATA',data),(library,'DATA',data),(library,'STORE',data/'Backups')):
            handle=patch.object(module,attr,value)
            handle.start()
            self.addCleanup(handle.stop)
        self.db=catalog.connect()
        self.addCleanup(self.db.close)
        tasks.init(self.db)
        self.root=self.base/'Short FX'
        self.root.mkdir()
        for f in ['Glass Knock','Glass Break','Wood Knock']:
            shutil.copy2(CLIP,self.root/(f+'.wav'))
        catalog.register(self.db,self.root,catalog.FX,0)
        catalog.scan(self.db,str(self.root),catalog.FX,0)
        self.row=self.db.execute('SELECT * FROM files ORDER BY name').fetchone()
        self.file=self.row['path']

    def check(self):
        return ps.check_file(self.db,self.file,lambda:False,lambda *_:None)

    def profile(self):
        return preference.recommend(self.db,{'behavior':ps.enabled(self.db)})

    def test_opt_in_and_forget(self):
        for kind in ['plays','drags','baskets']:
            self.assertEqual(ps.count(self.db,kind,[self.file]),0)
        self.assertEqual(ps.state(self.db)['events'],0)
        ps.configure(self.db,{'behavior':True})
        ps.count(self.db,'plays',[self.file,self.file])
        self.assertEqual(self.profile()['implicit'],0)
        ps.count(self.db,'plays',[self.file])
        ps.count(self.db,'plays',[self.file])
        self.assertEqual(self.profile()['implicit'],1)
        ps.count(self.db,'drags',[self.file])
        ps.count(self.db,'baskets',[self.file])
        self.assertEqual(ps.configure(self.db,{'behavior':False})['events'],5)
        self.assertEqual(self.profile()['implicit'],0)
        ps.vote(self.db,self.row,-1)
        self.assertEqual(self.profile()['negative'],1)
        self.db.execute("UPDATE files SET rating=5,tags='manual' WHERE id=?",(self.row['id'],))
        self.db.commit()
        self.assertEqual(self.profile()['positive'],0)
        self.check()
        result=ps.configure(self.db,{'reset':True})
        self.assertEqual((result['votes'],result['events'],result['behavior']),(0,0,False))
        self.assertEqual(self.profile()['positive'],1)
        self.assertTrue(ps.report_for(self.db,self.row)['full'])
        self.assertEqual(self.db.execute("SELECT count(*) FROM files WHERE tags='manual'").fetchone()[0],1)

    def test_relink_and_restore(self):
        ps.configure(self.db,{'behavior':True})
        ps.count(self.db,'drags',[self.file])
        ps.vote(self.db,self.row,1)
        q=self.check()
        self.assertTrue(q['full'])
        target=self.base/'FX new'
        shutil.copytree(self.root,target)
        os.utime(target/Path(self.file).name,(1200000000,1200000000))
        args=dict(old=str(self.root),new=str(target),state=UI,verify=True)
        preview=library.relocate(self.db,args)
        result=library.relocate(self.db,dict(args,token=preview['token']))
        new=self.db.execute('SELECT * FROM files WHERE id=?',(self.row['id'],)).fetchone()
        self.assertEqual(Path(new['path']).parent,target)
        self.assertEqual(ps.state(self.db,new)['quality'],q)
        self.assertEqual(ps.state(self.db,new)['vote'],1)
        ps.configure(self.db,{'reset':True})
        library.restore(self.db,result['backup'],UI)
        data=ps.state(self.db,self.row)
        self.assertFalse(data['behavior'])
        self.assertEqual((data['votes'],data['events']),(1,1))
        self.assertEqual(data['quality'],q)

    def test_pre_28_backup(self):
        backup=library.backup(self.db,UI,'legacy')
        db=sqlite3.connect(library.STORE/backup)
        try:db.executescript("DROP TABLE learning_options; DROP TABLE quality_reports; DROP TABLE preferences;")
        finally:db.close()
        ps.configure(self.db,{'behavior':True})
        library.restore(self.db,backup,UI)
        self.assertFalse(ps.state(self.db)['behavior'])
        self.assertTrue(self.check()['full'])

    def test_file_replacement_invalidates_checks(self):
        self.check()
        ps.vote(self.db,self.row,1)
        os.utime(self.file,(1000000000,1000000000))
        with self.assertRaises(ValueError):self.check()
        self.assertFalse(ps.state(self.db,self.row)['quality']['full'])
        catalog.scan(self.db,str(self.root),catalog.FX,0)
        self.assertEqual(ps.state(self.db)['votes'],0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM quality_reports").fetchone()[0],0)

    def test_cancel_batch_keeps_committed_only(self):
        paths=[x[0] for x in self.db.execute('SELECT path FROM files')]
        def cancelled():
            return self.db.execute('SELECT count(*) FROM quality_reports').fetchone()[0]>0 and not self.db.in_transaction
        with self.assertRaises(InterruptedError):
            ps.check_batch(self.db,paths,cancelled,lambda *_:None)
        self.assertEqual(self.db.execute('SELECT count(*) FROM quality_reports').fetchone()[0],1)


if __name__=='__main__':
    unittest.main()
