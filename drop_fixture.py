from pathlib import Path
import shutil,os
import soundfile as sf,numpy as np
probe=Path('desktop/drop-test').resolve()
probe.mkdir(exist_ok=True)
out=probe/'runtime'
shutil.copytree('dist/SoundShelf Studio',out,dirs_exist_ok=True)
exe=out/'SoundShelf Studio.exe'
exe.replace(out/'ShelfProbe.exe')
os.environ['SOUNDSHELF_DATA']=str(probe/'data')
import catalog
audio=probe/'clips'
audio.mkdir(exist_ok=True)
f=audio/'ShelfTest_48k.wav'
x=np.arange(48000*5)/48000
sf.write(f,.008*np.sin(2*np.pi*240*x)*np.sin(2*np.pi*2*x)**6,48000,subtype='PCM_24')
db=catalog.connect()
root=catalog.register(db,str(audio),catalog.FX,0)
catalog.scan(db,root,catalog.FX,0,report=lambda s:None)
db.close()
code=out/'resources/app'
(code/'main.js').write_text('''process.env.SOUNDSHELF_DATA=require("path").resolve(process.resourcesPath,"..","..","data")
require("electron").app.setPath("userData",process.env.SOUNDSHELF_DATA)
''' + Path('desktop/main.js').read_text(encoding='utf-8').replace("mode:'library',dock:true,pin:false,edge:true,width:374","mode:'production',dock:true,pin:true,edge:false,width:708").replace("  dragging=true","  console.log('probe: starting drag');dragging=true").replace("    if(!pressed||qa)return","    fs.appendFileSync(join(process.env.SOUNDSHELF_DATA,'test.log'),JSON.stringify({pressed,paths})+'\\n');if(!pressed||qa)return").replace("  finally{endDrag()}","  finally{endDrag();fs.appendFileSync(join(process.env.SOUNDSHELF_DATA,'test.log'),'drag ended\\n')}"),encoding="utf8")
(code/'studio.js').write_text(Path('desktop/studio.js').read_text(encoding='utf-8').replace("init()\n","init().then(()=>{volume(0);if(paths.length)choose(0,false)})\n"),encoding='utf8')
print(out)

with (code/'main.js').open('a',encoding='utf8') as file:
    file.write("""
setInterval(()=>{if(win&&!win.isDestroyed())fs.writeFileSync(join(process.env.SOUNDSHELF_DATA,'probe-state.log'),JSON.stringify([win.isAlwaysOnTop(),win.isVisible(),win.isFocused(),win.getOpacity(),prefs,dragging]))},250)""")
