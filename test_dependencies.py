"""Small isolated media copies. No real projects, DAW or user database."""
import tempfile
import hashlib
import json
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch
import catalog
import dependencies as dep
import project_usage as usage
import preference

def nop(*_):pass
def go():return False


class DependencyTest(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base=Path(folder.name).resolve()
        self.root=self.base/'Library'
        self.media=self.base/'Media'
        self.root.mkdir()
        self.media.mkdir()
        self.orig=self.root/'A.wav'
        self.orig.write_bytes(b'first')
        self.same=self.media/'Copy.wav'
        shutil.copyfile(self.orig,self.same)
        (self.media/'A.wav').write_bytes(b'other')
        with patch.object(catalog,'DATA',self.base/'db'):
            self.db=catalog.connect()
        self.addCleanup(self.db.close)
        self.scan()
        self.text=f"SS1\t{self.base/'Game.rpp'}\n1\t{self.orig}\n5\tMedia\\Copy.wav\n2\tMedia\\A.wav\n"
        self.code=usage.ingest(self.db,self.text)

    def scan(self):
        catalog.register(self.db,self.root,catalog.FX,0)
        catalog.scan(self.db,str(self.root),catalog.FX,0)

    def preview(self,fl=False):
        return dep.preview(self.db,dict(directory=self.media,code=None if fl else self.code),nop,go)

    def accept(self,plan):
        choices={r["source"]:r["candidates"][0]["id"] for r in plan["rows"] if r["candidates"]}
        return dep.apply(self.db,dict(token=plan["token"],choices=choices),nop,go)

    def test_exact_identity(self):
        p=self.preview()
        self.assertEqual({r['name']:len(r['candidates']) for r in p['rows']},{'Copy.wav':1,'A.wav':0})
        self.assertEqual(usage.state(self.db)['projects'][0]['items'],1)
        self.accept(p)
        usage.ingest(self.db,self.text)
        r=usage.state(self.db)['projects'][0]
        self.assertEqual((r['items'],r['sounds'],r['missed']),(6,1,2))
        self.assertEqual(preference.recommend(self.db,dict(useProjects=True))['implicit'],1)
        usage.ingest(self.db,self.text.splitlines()[0])
        self.assertEqual(usage.state(self.db)['projects'][0]['items'],0)

    def test_duplicate(self):
        shutil.copyfile(self.orig,self.root/'B.wav')
        self.scan()
        p=self.preview()
        self.assertEqual(max(len(r['candidates']) for r in p['rows']),2)
        key=next(r['source'] for r in p['rows'] if r['candidates'])
        with self.assertRaises(ValueError):
            dep.apply(self.db,dict(token=p['token'],choices={key:999}),nop,go)
        dep.apply(self.db,dict(token=p['token'],choices={}),nop,go)
        self.assertEqual(usage.state(self.db)['projects'][0]['sounds'],1)

    def test_stale(self):
        p=self.preview()
        self.same.write_bytes(b'changed')
        with self.assertRaises(ValueError):self.accept(p)
        self.same.write_bytes(b'first')
        p=self.preview()
        usage.ingest(self.db,self.text.replace('5\t','4\t'))
        with self.assertRaises(ValueError):self.accept(p)
        p=self.preview()
        self.orig.write_bytes(b'changed')
        with self.assertRaises(ValueError):self.accept(p)

    def test_fl_review(self):
        p=self.preview(True)
        self.assertEqual(len(usage.state(self.db)['projects']),1)
        view=self.accept(p)
        self.assertTrue(view['fl'])
        self.assertEqual(len(usage.state(self.db)['projects']),2)
        self.same.unlink()
        self.accept(self.preview(True))
        self.assertFalse(self.db.execute("SELECT * FROM project_refs WHERE project=?",(view['code'],)).fetchall())
        usage.configure(self.db,dict(action='remove',code=view['code']))
        self.assertFalse(usage.dependencies(self.db,view['code']))

    def test_archive(self):
        self.accept(self.preview())
        params=dict(code=self.code,directory=self.base)
        with self.assertRaises(InterruptedError):dep.archive(self.db,params,nop,lambda:True)
        self.assertFalse(list(self.base.glob('.shelf-*')))
        r=dep.archive(self.db,params,nop,go)
        out=Path(r['path'])
        body=(out/'manifest.json').read_text(encoding='utf8')
        self.assertNotIn(str(self.root),body)
        data=json.loads(body)
        self.assertEqual(len(data['media']),1)
        self.assertEqual(data['unmatched'],2)
        self.assertEqual(len(data['dependencies']),3)
        entry=data['media'][0]
        self.assertEqual((out/entry['file']).read_bytes(),self.orig.read_bytes())
        self.assertEqual(hashlib.sha256(self.orig.read_bytes()).hexdigest(),entry['sha256'])

    def test_replacement(self):
        self.accept(self.preview())
        self.orig.write_bytes(b'replacement')
        self.scan()
        r=usage.state(self.db)['projects'][0]
        self.assertEqual((r['sounds'],r['missed']),(0,8))
        self.assertTrue(all(x['fid'] is None for x in usage.dependencies(self.db,self.code)))

if __name__=='__main__':unittest.main()
