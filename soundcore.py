"""Shared file rendering, non-destructive waveform extraction and streaming."""
import hashlib
import threading
import time
import os
from pathlib import Path
import numpy as np
import sounddevice as sd
import soundfile as sf
from catalog import DATA
from stretch import preview_blocks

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
        # A long recording can span millions of frames per bar. Bound every
        # decode, merging a bar's peak across chunks when a bin straddles them.
        offset=0
        chunk=min(65536,1048576//max(1,f.channels),32*stride)
        while offset<len(f):
            if stale(): return
            x=f.read(chunk,dtype="float32",always_2d=True)
            if not len(x): break
            env=np.max(np.abs(x),axis=1)
            i,remainder=divmod(offset,stride)
            starts=np.r_[0,np.arange(stride-remainder,len(env),stride)]
            y=np.maximum.reduceat(env,starts)
            target=values[i:i+len(y)]
            np.maximum(target,y,out=target)
            offset+=len(x)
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
        self.speed=1.
        self.pitch=0.

    def timing(self):
        point=self.clock
        if not point or point[0]!=self.token:return None
        token,origin,start,end,repeat,duration,written,cycles,*spans=point
        # The writer may have queued the next loop before the listener hears it.
        # Advance the UI cycle only when the output clock reaches that boundary.
        elapsed=min(written,max(0.,time.perf_counter()-origin))
        # Use actual output sample counts once each pass has finished. Even a
        # short repeating slice should not drift from fractional frame rounding.
        first_span,span=spans or [(end-start)*duration/self.speed,(end-repeat)*duration/self.speed]
        remain=elapsed-first_span
        cycle=0
        pos=start+elapsed*(end-start)/first_span if first_span>0 else start
        if cycles and span>0 and remain>=0:
            cycle=min(cycles,1+int(remain/span))
            pos=repeat+(remain-(cycle-1)*span)*(end-repeat)/span
        return dict(position=min(end,pos),seconds=duration,speed=self.speed,
                    cycle=cycle,underflows=self.underruns,playId=self.play_id)

    def stop(self):
        self.token+=1
        self.clock=None
        self.playing=False
    def play(self,start,end,repeat_from,speed=1.,pitch=0.):
        speed,pitch=float(speed),float(pitch)
        if not .5<=speed<=2 or not -12<=pitch<=12:
            raise ValueError("试听速度范围 0.5–2 倍，移调范围 ±12 半音")
        if not (0<=start<=end<=1 and 0<=repeat_from<=end):
            raise ValueError("试听选区超出范围")
        self.stop()
        token=self.token
        self.speed,self.pitch=speed,pitch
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
                        first_span=(end-start)*duration/speed
                        span=(end-repeat_from)*duration/speed
                        loop_audio=[]
                        def cancelled():return token!=self.token
                        while token==self.token:
                            i,j=int(first*len(f)),int(end*len(f))
                            if i>=j: break
                            before=written
                            # Reuse (pre-gain) blocks for short repeated slices.
                            cache=self.loop and first==repeat_from and span<=2 and not loop_audio
                            blocks=loop_audio or preview_blocks(f,i,j,out_rate,channels,speed,pitch,cancelled)
                            for data in blocks:
                                if cancelled():break
                                if cache:loop_audio.append(data)
                                underflow=stream.write(np.clip(data*self.gain,-1.,1.))
                                if cancelled():break
                                if underflow and written:self.underruns+=1
                                if origin is None or underflow:
                                    origin=time.perf_counter()+stream.latency-written/out_rate
                                written+=len(data)
                                self.clock=(token,origin,start,end,repeat_from,duration,written/out_rate,cycle,first_span,span)
                                self.position=min(end,first+(written-before)*speed/(out_rate*duration))
                            if not self.loop or written==before or cancelled(): break
                            if not cycle:first_span=(written-before)/out_rate
                            if first==repeat_from:span=(written-before)/out_rate
                            cycle+=1
                            first=repeat_from
                        if token!=self.token: stream.abort()
            except Exception as e:
                if token==self.token: self.on_error(path,str(e))
            finally:
                if token==self.token: self.on_end(token)
        threading.Thread(target=task,daemon=True).start()

