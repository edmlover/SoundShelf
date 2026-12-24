"""Standalone queue regression. No writes to the user's catalog."""
import os,time,tempfile,threading
from pathlib import Path
from unittest.mock import patch
import numpy as np
import soundfile as sf
temp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ['SOUNDSHELF_DATA']=temp.name
from catalog import connect,register,scan,FX
from tasks import TaskQueue
from soundcore import Transport
import engine

def test_queue():
    events=[]
    q=TaskQueue(lambda **m:events.append(m),engine.filters,engine.item)
    db=connect()
    folder=Path(temp.name)/'sfx'
    folder.mkdir()
    f=folder/'long.wav'
    broken=folder/'broken.wav'
    broken.write_bytes(b'abc')
    sf.write(f,np.sin(np.arange(48000*42)*.03)*.08,48000)
    register(db,folder,FX,1)
    scan(db,str(folder),FX,1)
    db.execute("UPDATE files SET fixed='人工标签',rating=5 WHERE path=?",(str(f),))
    db.commit()
    q.ensure()
    try:q.submit(dict(type='analyze',paths=[]))
    except ValueError:pass
    else:raise AssertionError('explicit empty paths')
    gate=threading.Event()
    q.pool.submit(gate.wait,2)
    data=dict(type='analyze',paths=[str(f),str(broken),str(folder/'missing.wav')],profile='dense')
    run=q.submit(data)
    assert q.submit(data)==dict(id=run['id'],duplicate=True)
    cancel=q.submit(dict(type='analyze',paths=[str(f)]))
    q.control('cancel',cancel['id'])
    assert len(q.history(db,{})['active'])==1
    gate.set()
    def until(test):
        limit=time.monotonic()+20
        while not test():
            if time.monotonic()>limit:raise AssertionError(events[-1])
            time.sleep(.01)
    until(lambda:len([e for e in events if e['state']=='running'])>0)
    q.control('pause',run['id'])
    assert q.history(db,{})['active'][0]['state']=='paused'
    q.control('resume',run['id'])
    until(lambda:not q.busy())
    logs=q.history(db,dict(id=run['id']))
    assert len(logs['items'])==3,logs
    assert len(q.history(db,dict(errors=True))['items'])==2
    assert q.history(db,dict(term='long.wav'))['items'][0]['windows']==5
    assert next(t for t in logs['runs'] if t['id']==run['id'])['state']=='partial',logs['runs']
    row=engine.item(str(f),db)
    assert row['material']=='人工标签' and row['rating']==5
    q.shutdown()
    q=TaskQueue(lambda **m:None,engine.filters,engine.item)
    q.ensure()
    assert len(q.history(db,{})['items'])==3
    db.close()
    q.shutdown()
    print('Queue, deduplication, pause, cancellation, 5-window inference, unreadable files, user edits and persistent history OK')

def test_clock():
    a=Transport()
    a.clock=(0,10,.25,.75,.25,1.,1.6,3)
    with patch('soundcore.time.perf_counter',return_value=10.48):
        assert a.timing()['cycle']==0 and abs(a.timing()['position']-.73)<.001
    with patch('soundcore.time.perf_counter',return_value=11.03):
        assert a.timing()['cycle']==2 and abs(a.timing()['position']-.28)<.001
    a.stop()
    assert a.timing() is None
    print('Buffered loop clock and stop OK')

if __name__=='__main__':
    test_clock()
    test_queue()
