"""Tiny local integration fixtures. No live DAW or user database."""
import sys,os,tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
import numpy as np
import soundfile as sf
import catalog,library,preference,project_usage as usage,layer_mix as mix
from test_music_store import seed


class Design(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        data=self.base/'qa-data'
        for m,k,v in ((catalog,'DATA',data),(mix,'DATA',data),(usage,'INBOX',data/'ReaperInbox')):
            mock=patch.object(m,k,v)
            mock.start()
            self.addCleanup(mock.stop)
        self.db=catalog.connect()
        self.addCleanup(self.db.close)
        seed(self.db,self.base/'Signals')
        self.files=[r[0] for r in self.db.execute('SELECT path FROM files ORDER BY name')]
        self.impulse=self.files[2]
        self.header=f"SS1\t{self.base/'Scene.rpp'}\n"

    def test_render(self):
        layers=[dict(path=self.impulse,pan=-100,db=6),dict(path=self.impulse,pan=100,ms=25)]
        dry=Path(self.impulse).read_bytes()
        a=mix.render(layers,'mix')
        b=mix.render(layers,'stems')
        pcm,sr=sf.read(a['paths'][0])
        self.assertEqual(sr,48000)
        self.assertAlmostEqual(np.abs(pcm).max(),.95,places=5)
        self.assertEqual(np.argmax(np.abs(pcm[:,1]))-np.argmax(np.abs(pcm[:,0])),1200)
        self.assertTrue(np.allclose(pcm,sum(sf.read(f)[0] for f in b['paths']),atol=1e-6))
        self.assertEqual(Path(self.impulse).read_bytes(),dry)

    def test_speed(self):
        r=mix.render([dict(path=self.files[1],speed=.75,pitch=2)],'preview')
        self.assertAlmostEqual(r['seconds'],.6,places=3)
        self.assertTrue(np.isfinite(sf.read(r['paths'][0])[0]).all())
        with self.assertRaises(ValueError):mix.render([dict(path=self.impulse,mute=True)],'preview')
        with self.assertRaises(ValueError):mix.render([dict(path=self.impulse,ms=-1)],'mix')

    def test_project(self):
        self.assertFalse(usage.sync(self.db))
        usage.configure(self.db,dict(enabled=True))
        f=usage.INBOX/('1'*32+'.shelf')
        for _ in range(2):
            f.write_text(self.header+f"30\t{self.impulse}\n3\tAudio\\03 Impulse.wav\n")
            self.assertTrue(usage.sync(self.db))
            self.assertFalse(f.exists())
        stats=usage.state(self.db)['projects']
        self.assertEqual(len(stats),1)
        self.assertEqual((stats[0]['sounds'],stats[0]['items'],stats[0]['missed']),(1,30,3))
        self.assertEqual(preference.recommend(self.db,{})['implicit'],0)
        self.assertEqual(preference.recommend(self.db,dict(useProjects=True))['implicit'],1)
        self.db.execute("UPDATE files SET rating=1 WHERE path=?",(self.impulse,))
        self.db.commit()
        r=preference.recommend(self.db,dict(useProjects=True))
        self.assertEqual((r['negative'],r['implicit']),(1,0))
        usage.ingest(self.db,self.header)
        self.assertEqual(usage.state(self.db)['projects'][0]['items'],0)
        self.assertEqual(usage.configure(self.db,dict(action="clear"))['projects'],[])
        self.assertFalse((usage.INBOX/'enabled').exists())

    def test_migration(self):
        old=self.base/'Signals'
        new=self.base/'Other'
        state=dict(basket=[self.impulse],recent=[],open=[],shelves=[
             dict(name='A',files=[self.impulse],layers=[dict(path=self.impulse,pitch=3)]),
             dict(name='B',files=[self.files[0]],layers=[])])
        changed=library.remap(json.loads(library.state_json(state)),old,new)
        self.assertEqual(changed['shelves'][0]['layers'][0]['path'],changed['basket'][0])
        self.assertEqual(changed['shelves'][1]['files'][0],str(new/Path(self.files[0]).name))

    def test_lua(self):
        sys.path.insert(0,str(Path(__file__).parent/'build/qa-lua'))
        try:from lupa.lua54 import LuaRuntime
        except ImportError:self.skipTest('QA-only Lua 5.4 runner unavailable')
        lua=LuaRuntime()
        usage.configure(self.db,dict(enabled=True))
        lua.globals().data_path=str(usage.INBOX.parent)
        lua.globals().source_file=self.impulse
        lua.globals().project_file=str(self.base/'测试.rpp')
        lua.execute("""
          os.getenv=function(k) return data_path end
          now=10; dirty=1; rev=1; n=6; guid=10
          reaper={EnumProjects=function() return 42,project_file end,
           IsProjectDirty=function()return dirty end,ValidatePtr=function()return true end,
           GetProjectStateChangeCount=function()return rev end,
           time_precise=function()return now end, defer=function(fn)nextTick=fn end,
           CountMediaItems=function()return n end,GetMediaItem=function(_,i)return i+1 end,
           GetMediaItemInfo_Value=function(i,k)if k=='B_MUTE' then return i==3 and 1 or 0 end return 1 end,
           GetMediaItemTrack=function(i)return i end,GetParentTrack=function(i)if i==6 then return 7 end end,
           GetMediaTrackInfo_Value=function(t)return (t==5 or t==7) and 1 or 0 end,
           GetActiveTake=function(i)return i end,TakeIsMIDI=function(t)return t==4 end,
           GetMediaItemTakeInfo_Value=function()return 1 end,GetMediaItemTake_Source=function(i)return i end,
           GetMediaSourceParent=function(s)if s==2 then return 1 end end,
           GetMediaSourceFileName=function(s)assert(s==1);return source_file end,
           genGuid=function()guid=guid+1;return string.format('%032x',guid) end,
           ShowMessageBox=function(e)error(e) end}
        """)
        lua.execute((Path(__file__).parent/'desktop/SoundShelf_REAPER.lua').read_text(encoding='utf-8-sig'))
        self.assertFalse(usage.sync(self.db))
        lua.execute('now=13;dirty=0;nextTick()')
        self.assertTrue(usage.sync(self.db))
        self.assertEqual(usage.state(self.db)['projects'][0]['items'],2)
        lua.execute('now=16;nextTick()')
        self.assertFalse(usage.sync(self.db))
        lua.execute('now=19;rev=2;n=0;nextTick()')
        self.assertTrue(usage.sync(self.db))
        self.assertEqual(usage.state(self.db)['projects'][0]['items'],0)
if __name__=='__main__':unittest.main()
