"""Run with .venv\Scripts\python.exe -X utf8 test_app.py on Windows."""
import tempfile
import os
import time
from pathlib import Path
import numpy as np
import soundfile as sf
from PySide6.QtTest import QTest

tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
root=Path(tmp.name)/"小包"
root.mkdir()
os.environ["SOUNDSHELF_DATA"]=str(Path(tmp.name)/"testdb")
from app import *
from analyze import read_audio
from catalog import identify
from audio import overview
app=QApplication([])
app.setStyleSheet(STYLE)
db=connect()
f=root/"WOODHit_木头 test.wav"
g=root/"Glass falling.flac"
h=root/"silence.aif"
y=np.zeros((48000,2),'f')
y[:,0]=np.sin(np.arange(48000)/20)*.75
y[:,1]=-y[:,0]
sf.write(f,y,48000,subtype="PCM_24")
sf.write(g,y*.85,44100)
sf.write(h,y*0,48000,format="AIFF")
(root/"broken.wav").write_bytes(b"1234")
assert identify("hat_glass.wav",[],MUSIC)==("踩镲","")
assert identify("foo.wav",["Rock The Speakerbox - COLLISION"],FX)[1]==""
assert "接近静音" in read_audio(h)[0][-1]
assert np.max(read_audio(f)[1])>.7
assert scan(db,register(db,root,FX,0),FX,0)==4
batch_analyze(db)
assert db.execute("select count(*) from files where state=-1").fetchone()[0]==1
w=Window()
w.show()
w.search.setText("木头 test")
w.focus_table()
assert w.model.total==1 and w.current["name"]==f.name
w.rate(5)
assert w.current["rating"]==5
w.patch("tags=?",["清脆"])
w.reset()
w.search.setText("清脆")
w.focus_table()
assert w.model.total==1
w.reset()
w.nav.setCurrentRow(3)
assert w.model.total==1
w.reset()
w.sort.setCurrentIndex(5)
assert w.model.total==2 and w.current["name"]==f.name
w.similar()
assert w.model.total==1 and w.current["name"]==g.name
w.end_similar()
w.mat.setCurrentText("木头")
assert w.model.total==1
for _ in range(40): time.sleep(.01); app.processEvents()
assert w.wave.bars is not None
w.wave.region=(.2,.5)
out=w.prepare()[0]
data,sr=sf.read(out,dtype='float32')
assert sr==48000 and np.array_equal(data,sf.read(f,dtype='float32')[0][9600:24000])
print("Clip OK",data.shape)
w.wave.region=None
assert w.prepare()==[str(f)]
w.audio.gain=0.
errors=[]
w.audio.error.connect(lambda p,msg:errors.append(msg))
w.play(True)
for i in range(80):
    time.sleep(.04); app.processEvents()
    if not w.audio.playing: break
assert not w.audio.playing and not errors,errors
print("Muted stream OK")
w.selected_job()
while w.job:
    time.sleep(.04); app.processEvents()
assert w.current["rating"]==5 and w.current["state"]==1
scan(db,str(root),FX,0)
assert db.execute("SELECT rating FROM files WHERE name=?",(f.name,)).fetchone()[0]==5
g.unlink()
scan(db,str(root),FX,0)
assert db.execute("SELECT count(*) FROM files WHERE missing=1").fetchone()[0]==1
w.close()
db.close()
print("All checks passed")



