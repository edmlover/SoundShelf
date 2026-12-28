import math
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr

from catalog import HOME, FX, DATA, connect

def read_audio(path, cancelled=lambda:False, window=10, native=False, reference=False):
    with sf.SoundFile(path) as f:
        rate,ch,encoding = f.samplerate,f.channels,f.subtype
        if rate < 1000 or ch > 128:
            raise ValueError("不支持的采样率或声道数")
        peak,run,frames,active = 0.,False,0,0
        collected = []
        need = window*rate
        # Only indexing needs a full technical scan. Queries keep a bounded active opening.
        for block in f.blocks(blocksize=max(4096,262144//ch),dtype="float32",always_2d=True):
            if cancelled(): raise InterruptedError
            if not np.isfinite(block).all(): raise ValueError("音频含有非有限数值")
            absolute = np.abs(block)
            p = float(absolute.max())
            peak = max(peak,p)
            if p>=0.9999:
                high = absolute>=0.9999
                run |= bool((high[2:] & high[1:-1] & high[:-2]).any())
            frames += len(block)
            envelope = absolute.max(axis=1) if ch>1 else absolute[:,0]
            active += np.count_nonzero(envelope>0.0001)
            if need and (p>0.0001 or collected):
                start = 0 if collected else max(0,int(np.argmax(envelope>0.0001))-rate//20)
                x = block[start:start+need]
                mono = x.mean(axis=1) if ch>1 else x[:,0].copy()
                if ch>1 and np.max(np.abs(mono)) < 0.01*np.max(absolute[start:start+need]):
                    mono = x[:,np.argmax(absolute[start:start+need].max(axis=0))].copy()
                collected.append(mono)
                need -= len(x)
            if reference and (not need or (not collected and frames>=30*rate)): break
        if not frames: raise ValueError("空文件")
        dbfs = max(-144.,20*math.log10(max(peak,1e-8)))
        flags=[]
        if run or peak>1.0: flags.append("疑似削波")
        if dbfs < -75: flags.append("接近静音")
        elif dbfs < -40: flags.append("电平低")
        if active/frames < 0.005 and frames>rate and dbfs>=-75: flags.append("静音段长")
        if rate < 32000: flags.append("低采样率")
        meta = ((len(f) if reference else frames)/rate,rate,ch,encoding,dbfs," · ".join(flags))
        if not collected or dbfs < -75: return meta,None
        x = np.concatenate(collected)
        if rate!=48000: x=soxr.resample(x,rate,48000)
        if not len(x): return meta,None
        x=x[:window*48000]
        if native: return meta,x[None,:]
        data=np.zeros((1,480000),np.float32)
        count=480000//len(x)
        data[0,:count*len(x)].reshape(count,len(x))[:] = x
        return meta,data

class Encoder:
    def __init__(self,threads=4):
        import onnxruntime as ort
        paths = HOME/"models"
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=threads
        opts.add_session_config_entry("session.intra_op.allow_spinning","0")
        self.model=ort.InferenceSession(str(paths/"clap_audio.onnx"),opts,providers=["CPUExecutionProvider"])
        self.load_labels(paths/"labels.npz")
    def load_labels(self,path):
        with np.load(path) as labels:
            self.names = labels.files
            self.bank = np.stack([labels[n] for n in self.names])
    def encode(self, x):
        return self.model.run(None,{"waveform":x})[0][0]
    def scores(self,v):
        return {key:float(score) for key,score in zip(self.names,self.bank@v)}
    def classify(self,v,kind,caution=1.):
        if v is None: return "","","",None
        scores=self.scores(v)
        family="1" if kind==FX else "2"
        def rank(f):
            return sorted(((s,k[1:]) for k,s in scores.items() if k.startswith(f)),reverse=True)
        cats, mats=rank(family),rank("0")
        val,label=cats[0]
        guess=label if val>=0.17 and val-cats[1][0]>=0.012*caution else ""
        best,mat=mats[0]
        margin=best-mats[1][0]
        alt=" / ".join(x[1] for x in mats[:3]) if kind==FX else ""
        candidate=mat if kind==FX and best>=max(0.20,val-0.012) and margin>=0.025*caution else ""
        return guess,candidate,alt,margin

def batch_analyze(db,ids=None,cancelled=lambda:False,report=print):
    total=len(ids) if ids is not None else db.execute("SELECT count(*) FROM files WHERE state=0 AND missing=0").fetchone()[0]
    if not total: return 0
    encoder=Encoder()
    start=time.monotonic()
    done=last=errors=0
    while not cancelled():
        if ids is None:
            rows=db.execute("SELECT id,path,kind,stamp FROM files WHERE state=0 AND missing=0 AND id>? ORDER BY id LIMIT 32",(last,)).fetchall()
        else:
            subset=ids[last:last+32]
            if not subset: break
            last+=len(subset)
            rows=db.execute("SELECT id,path,kind,stamp FROM files WHERE id IN ("+",".join("?"*len(subset))+")",tuple(subset)).fetchall()
        if not rows: break
        pending=[]
        for row in rows:
            if cancelled(): break
            fid,path,kind,stamp=row
            if ids is None: last=fid
            try:
                meta,x=read_audio(path,cancelled)
                v=encoder.encode(x) if x is not None else None
                result=encoder.classify(v,kind)
                pending.append((fid,stamp,meta,result,v,None))
            except InterruptedError: break
            except (OSError,ValueError,RuntimeError,sf.LibsndfileError) as e:
                errors+=1
                pending.append((fid,stamp,None,None,None,str(e)))
            done+=1
        with db:
            for fid,stamp,meta,result,v,err in pending:
                if err:
                    db.execute("UPDATE files SET state=-1,error=? WHERE id=? AND stamp=?",(err,fid,stamp))
                    continue
                ok=db.execute("""UPDATE files SET seconds=?,rate=?,channels=?,encoding=?,peak=?,warning=?,
                    guess=?,candidate=?,alt=?,margin=?,analysis_model='clap',state=1,error=NULL WHERE id=? AND stamp=?""",(*meta,*result,fid,stamp))
                if ok.rowcount and v is not None:
                    db.execute("INSERT OR REPLACE INTO vectors VALUES(?,?)",(fid,v.astype("float16").tobytes()))
        dt=time.monotonic()-start
        report(f"听音分析    {done:,} / {total:,}    {done/max(.01,dt):.1f} 条/秒    异常 {errors}")
    return done

def rank_similar(db,ref=None,model="clap"):
    """Blockwise cosine scoring. Never load the entire collection of vectors into memory."""
    db.execute("CREATE TEMP TABLE IF NOT EXISTS ranked(id INTEGER PRIMARY KEY,score REAL)")
    db.execute("DELETE FROM ranked")
    if model=="clap":
        source=" FROM vectors JOIN files USING(id) WHERE state=1 AND missing=0"
        args=[]
    else:
        source=""" FROM model_vectors JOIN files ON files.id=fid AND files.stamp=model_vectors.stamp
                   WHERE state=1 AND missing=0 AND model=?"""
        args=[model]
    if ref is not None:
        row=db.execute("SELECT v"+source+" AND id=?",[*args,ref]).fetchone()
        if row is None: raise ValueError("这条素材在当前模型下没有声音向量，请先分析")
        target=np.frombuffer(row[0],np.float16).astype('f')
    else:
        pos=neg=None
        npos=nneg=0
        for rating,v in db.execute("SELECT rating,v"+source+" AND (rating>=4 OR rating IN (1,2))",args):
            vec=np.frombuffer(v,np.float16)
            if pos is None:pos,neg=np.zeros((2,len(vec)),np.float32)
            if rating>=4:
                pos+=vec
                npos+=1
            else:
                neg+=vec
                nneg+=1
        if not npos: raise ValueError("先用当前模型分析一些喜欢的声音，并给它们打 4 或 5 星")
        target=pos/npos-0.5*neg/max(nneg,1)
    target/=max(1e-7,np.linalg.norm(target))
    cur=db.execute("SELECT id,v"+source,args)
    while rows:=cur.fetchmany(2048):
        block=np.frombuffer(b"".join(r[1] for r in rows),np.float16).reshape(-1,len(target)).astype("f")
        sim=np.sum(block*target,axis=1)
        db.executemany("INSERT INTO ranked VALUES(?,?)",((r[0],float(s)) for r,s in zip(rows,sim)))
    db.commit()
