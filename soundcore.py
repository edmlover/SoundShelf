"""Shared file rendering, non-destructive waveform extraction and streaming."""
import hashlib
import threading
import time
import os
from pathlib import Path
import numpy as np
import sounddevice as sd
import soundfile as sf
import soxr
from catalog import DATA

def render_wav(path,a=0.,b=1.):
    """Cache a persistent 32-bit float clip, since a project may reference it."""
    path=Path(path)
    stamp=path.stat().st_mtime_ns
    with sf.SoundFile(path) as src:
        i,j=int(a*len(src)),int(b*len(src))
        if j<=i: raise ValueError("请选择更长的片段")
        key=hashlib.sha256(f"{path}|{stamp}|{i}|{j}".encode()).hexdigest()[:12]
        out=DATA/"Clips"/f"{path.stem[:80]}_{key}.wav"
        if out.exists(): return out
        out.parent.mkdir(exist_ok=True)
        tmp=out.with_suffix(".part")
        try:
            src.seek(i)
            with sf.SoundFile(tmp,"w",src.samplerate,src.channels,format="WAV",subtype="FLOAT") as target:
                for chunk in src.blocks(blocksize=32768,frames=j-i,dtype="float32"):
                    target.write(chunk)
            os.replace(tmp,out)
        finally:
            tmp.unlink(missing_ok=True)
        return out

def overview(path,stale):
    with sf.SoundFile(path) as f:
        if not len(f): raise ValueError("文件没有音频帧")
        info=(len(f)/f.samplerate,f.samplerate,f.channels,f.subtype)
        bins=2048
        stride=max(1,(len(f)+bins-1)//bins)
        values=np.zeros(bins,'f')
        for i in range(0,bins,32):
            if stale(): return
            x=f.read(32*stride,dtype="float32",always_2d=True)
            if not len(x): break
            env=np.max(np.abs(x),axis=1)
            y=np.maximum.reduceat(env,np.arange(0,len(env),stride))
            values[i:i+len(y)]=y
        return info,values[:min(bins,(len(f)+stride-1)//stride)]

class Transport:
    def __init__(self):
        self.token=0
        self.track=""
        self.gain=.55
        self.position=0.
        self.playing=False
        self.loop=False
        self.lock=threading.Lock()
        self.device=None
        self.latency=.06
        self.clock=None
        self.underruns=0
        self.play_id=0

    def timing(self):
        point=self.clock
        if not point or point[0]!=self.token:return None
        token,origin,start,end,repeat,duration,written,cycles=point
        # The writer may have queued the next loop before the listener hears it.
        # Advance the UI cycle only when the output clock reaches that boundary.
        elapsed=min(written,max(0.,time.perf_counter()-origin))
        span=(end-repeat)*duration
        remain=elapsed-(end-start)*duration
        cycle=0
        pos=start+elapsed/duration
        if cycles and span>0 and remain>=0:
            cycle=min(cycles,1+int(remain/span))
            pos=repeat+(remain-(cycle-1)*span)/duration
        return dict(position=min(end,pos),seconds=duration,
                    cycle=cycle,underflows=self.underruns,playId=self.play_id)

    def stop(self):
        self.token+=1
        self.clock=None
        self.playing=False
    def play(self,start,end,repeat_from):
        self.stop()
        token=self.token
        self.playing=True
        path=self.track
        self.position=start
        self.underruns=0
        device_id=self.device
        latency=self.latency
        def task():
            try:
                with self.lock:
                    if token!=self.token: return
                    device=sd.query_devices(device_id,kind="output")
                    out_rate=int(device["default_samplerate"])
                    channels=min(2,int(device["max_output_channels"]))
                    with sf.SoundFile(path) as f, sd.OutputStream(samplerate=out_rate,channels=channels,dtype="float32",latency=latency,device=device_id) as stream:
                        first=start
                        cycle=0
                        origin=None
                        written=0
                        duration=len(f)/f.samplerate
                        if not duration:raise ValueError("文件没有音频帧")
                        while token==self.token:
                            i,j=int(first*len(f)),int(end*len(f))
                            if i>=j: break
                            f.seek(i)
                            rs=soxr.ResampleStream(f.samplerate,out_rate,channels,dtype="float32")
                            while i<j and self.token==token:
                                block=f.read(min(j-i,max(128,f.samplerate//40)),dtype="float32",always_2d=True)
                                if not len(block): break
                                i+=len(block)
                                if channels==1: block=block.mean(axis=1,keepdims=True)
                                elif f.channels==1: block=np.repeat(block,2,axis=1)
                                else: block=block[:,:2].copy()
                                data=rs.resample_chunk(block,last=i>=j)
                                if len(data):
                                    underflow=stream.write(np.clip(data*self.gain,-1.,1.))
                                    if token!=self.token:break
                                    if underflow and written:self.underruns+=1
                                    if origin is None or underflow:
                                        origin=time.perf_counter()+stream.latency-written/out_rate
                                    written+=len(data)
                                    self.clock=(token,origin,start,end,repeat_from,duration,written/out_rate,cycle)
                                if token==self.token: self.position=i/len(f)
                            if not self.loop or i<j: break
                            cycle+=1
                            first=repeat_from
                        if token!=self.token: stream.abort()
            except Exception as e:
                if token==self.token: self.on_error(path,str(e))
            finally:
                if token==self.token: self.on_end(token)
        threading.Thread(target=task,daemon=True).start()

