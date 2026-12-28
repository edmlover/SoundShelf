"""Use the isolated QA runtime from SoundShelf, never attach to a live session."""
import subprocess
from pathlib import Path
import sys
import json

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'build/qa-lua'))
from lupa.lua54 import LuaRuntime

cases=[{'name':'Late.wav','duration':.25,'position':2},
       {'name':'Short.wav','duration':.05,'position':1},
       {'name':'早:Early.wav','duration':.2,'position':0},
       {'name':'Muted.wav','duration':.8,'position':2,'muted':True}]
runtime=LuaRuntime()
runtime.globals().items=runtime.table_from(cases,recursive=True)
runtime.execute("""
reaper={
 CountSelectedMediaItems=function(_) return #items end,
 GetSelectedMediaItem=function(_,i) return items[i+1] end,
 GetActiveTake=function(x) return x end,
 GetTakeName=function(x) return x.name end,
 GetMediaItemInfo_Value=function(x,k)
   if k=='D_POSITION' then return x.position end
   if k=='D_LENGTH' then return x.duration end
   if k=='B_MUTE' then return x.muted and 1 or 0 end
   error(k)
 end,
 ShowConsoleMsg=function(t) output=t end
}
""")
for extra in [{},dict(prefix='a\\" % * |',start=9999,skipMute=False),dict(contains='Late',sourceName=False)]:
    js="""const f=require('./core'),[c,rows]=JSON.parse(require('fs').readFileSync(0,'utf8'))
    const cfg={...f.defaults,...c}
    console.log(JSON.stringify({lua:f.lua(cfg),out:f.run(cfg,rows)}))"""
    response=json.loads(subprocess.check_output(['node','-e',js],cwd=here,input=json.dumps([extra,cases]).encode()))
    runtime.execute(response['lua'])
    valid=[r for r in response['out'] if r.get('label')]
    expected=[f"{r['a']:.3f} - {r['b']:.3f}   {r['label']}" for r in valid]
    assert runtime.globals().output.splitlines()[1:]==expected
print('Lua 5.4 mock and visual preview agree on 3 configurations')
