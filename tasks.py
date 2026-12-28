"""Single local analysis worker with per-file commits and a durable, queryable log."""
import json, threading, time, uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import soundfile as sf
import soxr
import music_store
from catalog import connect,scan
from analyze import read_audio
from analysis_eta import PROFILES,estimate,select_pending,window_count
from model_backend import Models,TIERS

def vectors(path,x,seconds,model,profile,native,stop):
    if x is None:return None,0
    parts=[model.encode(x)]
    count=window_count(seconds,profile)
    if count>1:
        with sf.SoundFile(path) as f:
            for offset in np.linspace(0,max(0,len(f)-10*f.samplerate),count,dtype=int)[1:]:
                if stop():raise InterruptedError
                f.seek(int(offset))
                block=f.read(10*f.samplerate,dtype="float32",always_2d=True)
                if len(block)==0 or np.abs(block).max()<.00018:continue
                mono=block.mean(axis=1)
                if np.max(np.abs(mono))<.01*np.max(np.abs(block)):mono=block[:,0]
                if f.samplerate!=48000:mono=soxr.resample(mono,f.samplerate,48000)
                if native:
                    data=mono[None,:480000]
                else:
                    data=np.zeros((1,480000),'f')
                    data[0,:min(len(mono),480000)]=mono[:480000]
                parts.append(model.encode(data))
    v=np.mean(parts,axis=0)
    return v/max(1e-8,np.linalg.norm(v)),len(parts)

def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS analysis_runs(
       id TEXT PRIMARY KEY, title TEXT, kind TEXT, profile TEXT, threads INTEGER, caution REAL,
       state TEXT, created REAL, ended REAL, total INTEGER DEFAULT 0, done INTEGER DEFAULT 0,
       errors INTEGER DEFAULT 0, detail TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS analysis_log(
       seq INTEGER PRIMARY KEY, run TEXT, fid INTEGER, path TEXT, at REAL,
       label TEXT, material TEXT, candidates TEXT, warning TEXT, error TEXT, windows INTEGER);
    CREATE INDEX IF NOT EXISTS ix_runlog ON analysis_log(run,seq);
    CREATE INDEX IF NOT EXISTS ix_soundlog ON analysis_log(fid);
    """)
    with db:
        columns={row[1] for row in db.execute("PRAGMA table_info(analysis_runs)")}
        for name,default in (("model","clap"),("device","cpu")):
            if name not in columns:
                db.execute(f"ALTER TABLE analysis_runs ADD COLUMN {name} TEXT NOT NULL DEFAULT '{default}'")
        db.execute("UPDATE analysis_runs SET state='interrupted',ended=? WHERE state IN ('running','paused','queued')",(time.time(),))

class TaskQueue:
    def __init__(self,send,filters,item):
        self.send,self.filters,self.item=send,filters,item
        self.lock=threading.RLock()
        self.pool=ThreadPoolExecutor(1)
        self.models=Models()
        self.pending={}
        self.warming=False
        self.setup=False
        self.conn=None
    def ensure(self):
        if not self.setup:
            self.conn=connect()
            init(self.conn)
            self.setup=True
    def busy(self):
        with self.lock:return bool(self.pending)
    def params(self,p):
        p=dict(p)
        if p.get('type') not in ('scan','analyze','music'):raise ValueError('未知任务')
        if ('ids' in p or 'paths' in p) and not (p.get('ids') or p.get('paths')):
            raise ValueError('请选择要分析的声音')
        p['ids']=list(dict.fromkeys(p.get('ids',[])))
        p['paths']=list(dict.fromkeys(p.get('paths',[])))
        if p['type']=='music':
            if not p['paths'] and not isinstance(p.get('scope'),dict):
                raise ValueError('请指定识别范围')
            p.update(threads=1,device='cpu',model='clap',profile='first')
        p['threads']=max(1,min(12,int(p.get('threads',4))))
        p['caution']=max(.5,min(2.,float(p.get('caution',1))))
        p['model']=p.get('model','clap')
        p['device']=p.get('device','cpu')
        if p['model'] not in ('clap',*TIERS) or p['device'] not in ('auto','cpu','cuda'):
            raise ValueError('未知分析模型或设备')
        if p['model']=='clap':p['device']='cpu'
        if p.get('profile') not in PROFILES or (p['model']=='clap' and p['profile']=='continuous'):
            p['profile']='first'
        return p
    def estimate(self,db,p):
        p=self.params(p)
        # An explicit empty group has already been rejected by params().
        with self.lock:
            queued=len(self.pending)+int(self.warming)
        return estimate(db,self.filters,p,self.models.ready(p),p.get('gpu',False),queued,inspect_headers=True)
    def warm(self,p):
        p=self.params(p)
        if p['model']=='clap' or not p.get('modelPath') or not p.get('python'):
            raise ValueError('请先选用一档本地 CLAP2 模型')
        with self.lock:
            if self.pending or self.warming:raise ValueError('分析或预热正在运行，可在任务结束后再试')
            self.warming=True
            self.pool.submit(self._warm,p)
        return True
    def _warm(self,p):
        try:
            model,device=self.models.open(p)
            if not self.models.ready(p):
                model.encode(np.zeros((1,480000),dtype='f'))
            result=dict(state='done',device=device)
        except Exception as exc:
            self.models.close()
            result=dict(state='failed',error=str(exc))
        with self.lock:
            self.warming=False
        self.send(event='modelWarm',model=p['model'],**result)
    def submit(self,p):
        self.ensure()
        p=self.params(p)
        if p['model']!='clap' and not (p.get('modelPath') and p.get('python')):
            raise ValueError('请先在模型管理连接本地模型和运行环境')
        signature=json.dumps({k:v for k,v in p.items() if k!='title'},sort_keys=True)
        with self.lock:
            for key,task in self.pending.items():
                if task['signature']==signature and not task['cancel'].is_set():
                    return dict(id=key,duplicate=True)
            key=uuid.uuid4().hex
            title=p.get('title') or ('刷新目录' if p['type']=='scan' else '分析声音')
            task=dict(id=key,title=title,signature=signature,p=p,cancel=threading.Event(),pause=threading.Event(),
                      state='queued',done=0,total=len(p['ids'])+len(p['paths']),errors=0,detail='',start=None,
                      model='music' if p['type']=='music' else p['model'],device='cuda' if p['device']=='cuda' or p['device']=='auto' and p.get('gpu') else 'cpu',
                      predicted=None,work=0.,timed=0)
            with self.conn:
                self.conn.execute("""INSERT INTO analysis_runs(id,title,kind,profile,threads,caution,state,created,total,model,device)
                    VALUES(?,?,?,?,?,?,'queued',?,?,?,?)""",(key,title,p['type'],p['profile'],p['threads'],p['caution'],time.time(),
                    task['total'],task['model'],task['device']))
            self.pending[key]=task
            self.progress(task)
            self.pool.submit(self.run,task)
            return dict(id=key,duplicate=False)
    def status(self,t):
        elapsed=time.monotonic()-t['start'] if t['start'] else 0
        eta=t['work']*(t['total']-t['done'])/t['timed'] if t['timed']>=2 and t['total'] else None
        return dict(id=t['id'],title=t['title'],kind=t['p']['type'],profile=t['p']['profile'],
          total=t['total'],done=t['done'],errors=t['errors'],state=t['state'],detail=t['detail'],elapsed=elapsed,eta=eta,
          model=t['model'],device=t['device'],predicted=t['predicted'])
    def progress(self,t):
        with self.lock:
            if t['state'] in ('queued','running','paused'):
                self.send(event='progress',**self.status(t))
    def control(self,cmd,key):
        with self.lock:
            t=self.pending.get(key) if key else next(iter(self.pending.values()),None)
            if not t:return
            if cmd=='cancel':
                t['cancel'].set()
                if t['state']=='queued':
                    with self.conn:
                        self.conn.execute("UPDATE analysis_runs SET state='stopped',ended=? WHERE id=?",(time.time(),t['id']))
                    del self.pending[t['id']]
                    t['state']='stopped'
                    self.send(event='complete',**self.status(t))
                    return
                t['detail']='正在停止…'
            elif t['state']!='queued':
                if cmd=='pause':
                    t['pause'].set()
                    t['state']='paused'
                else:
                    t['pause'].clear()
                    t['state']='running'
            self.progress(t)
    def shutdown(self):
        with self.lock:
            for t in self.pending.values():t['cancel'].set()
        self.pool.shutdown(wait=True)
        self.models.close()
        if self.conn:self.conn.close()
    def history(self,db,p):
        # Runs are created by the stdin thread before they can be queried.
        if not self.setup:return dict(active=[],runs=[],items=[])
        with self.lock:active=[self.status(t) for t in self.pending.values()]
        base=" FROM analysis_log JOIN analysis_runs ON analysis_runs.id=analysis_log.run WHERE 1"
        args=[]
        if p.get('id'):
            base+=' AND run=?'
            args.append(p['id'])
        if p.get('errors'):base+=" AND error!=''"
        if p.get('term'):
            base+=' AND instr(lower(path),lower(?))'
            args.append(p['term'])
        take=40
        logs=list(map(dict,db.execute("SELECT analysis_log.*,analysis_runs.model,analysis_runs.device"+base
                      +" ORDER BY seq DESC LIMIT ? OFFSET ?",args+[take+1,int(p.get('offset',0))])))
        runs=list(map(dict,db.execute("SELECT * FROM analysis_runs ORDER BY created DESC,rowid DESC LIMIT 80")))
        return dict(active=active,runs=runs,items=logs[:take],more=len(logs)>take)
    def run(self,t):
        key,p=t['id'],t['p']
        with self.lock:
            if key not in self.pending:return
            t['state']='running'
            t['start']=time.monotonic()
        db=None
        paused_seconds=0.
        def phase(msg):
            t['detail']=msg
            self.progress(t)
        def stop():
            nonlocal paused_seconds
            if t['pause'].is_set():
                start=time.monotonic()
                while t['pause'].is_set() and not t['cancel'].wait(.1):pass
                pause=time.monotonic()-start
                paused_seconds+=pause
                t['start']+=pause
            return t['cancel'].is_set()
        try:
            db=connect()
            with db:db.execute("UPDATE analysis_runs SET state='running' WHERE id=?",(key,))
            phase('正在准备…')
            if p['type']=='scan':
                offline=[]
                for path,kind,depth in db.execute("SELECT * FROM roots").fetchall():
                    if stop():break
                    if p.get('root') and path!=p['root']:continue
                    if not Path(path).is_dir():
                        if p.get('root'):raise FileNotFoundError('目录离线 '+path)
                        offline.append(path)
                        continue
                    n=scan(db,path,kind,depth,stop,phase)
                    t['done']+=n or 0
                if offline:
                    t['errors']=len(offline)
                    phase(f"已跳过 {len(offline)} 个离线目录，索引已保留")
            elif p['type']=='music':
                self.music(db,p,t,phase,stop,lambda:paused_seconds)
            else:
                self.analyze(db,p,t,phase,stop,lambda:paused_seconds)
            t['state']='stopped' if stop() else 'partial' if t['errors'] else 'done'
        except Exception as e:
            t['state']='failed'
            t['detail']=str(e)
        finally:
            if db is not None:
                try:
                    with db:db.execute("""UPDATE analysis_runs SET state=?,ended=?,done=?,total=?,errors=?,detail=? WHERE id=?""",
                        (t['state'],time.time(),t['done'],t['total'],t['errors'],t['detail'],key))
                except Exception as e:
                    t['state']='failed'
                    t['detail']=str(e)
                finally:db.close()
            with self.lock:
                self.pending.pop(key,None)
                self.send(event="complete",**self.status(t))
    def unavailable(self,db,t,fid,path,err):
        t['done']+=1
        t['errors']+=1
        t['detail']=Path(path).name
        with db:
            db.execute("INSERT INTO analysis_log(run,fid,path,at,error,windows) VALUES(?,?,?,?,?,0)",
                       (t['id'],fid,path,time.time(),err))
            db.execute("UPDATE analysis_runs SET done=?,errors=?,detail=? WHERE id=?",
                       (t['done'],t['errors'],t['detail'],t['id']))
        self.progress(t)
    def music(self,db,p,t,phase,stop,paused):
        ids=[]
        for path in p['paths']:
            if stop():return
            try:ids.append(self.item(path,db)['id'])
            except (OSError,ValueError) as exc:self.unavailable(db,t,None,path,str(exc))
        if not p['paths']:
            ids=music_store.pending(db,self.filters,p['scope'])
        ids=list(dict.fromkeys(ids))
        t['total']=len(ids)+t['done']
        if not ids:
            phase('没有可读取的声音' if t['errors'] else '范围内没有待识别的素材')
            return
        for fid in ids:
            if stop():break
            row=db.execute("SELECT * FROM files WHERE id=? AND missing=0",(fid,)).fetchone()
            if not row:
                self.unavailable(db,t,fid,'#'+str(fid),'素材不在当前索引中')
                continue
            path=row['path']
            phase(Path(path).name)
            started=time.monotonic()
            before=paused()
            try:
                report=music_store.analyze(row,stop)
                if stop():break
                data=music_store.save(db,row,report=report)
            except InterruptedError:break
            except Exception as exc:
                self.unavailable(db,t,fid,path,str(exc))
                continue
            t['work']+=max(0.,time.monotonic()-started-(paused()-before))
            t['timed']+=1
            t['done']+=1
            with db:
                db.execute("INSERT INTO analysis_log(run,fid,path,at,label,windows) VALUES(?,?,?,?,?,1)",
                           (t['id'],fid,path,time.time(),music_store.label(data)))
                db.execute("UPDATE analysis_runs SET done=?,total=?,errors=?,detail=? WHERE id=?",
                           (t['done'],t['total'],t['errors'],t['detail'],t['id']))
            self.send(event="musicResult",row=dict(path=path,**music_store.fields(db,row)),**self.status(t))

    def analyze(self,db,p,t,phase,stop,paused):
        ids=list(p['ids'])
        t['predicted']=estimate(db,self.filters,p,self.models.ready(p),p.get('gpu',False))
        for path in p['paths']:
            if stop():return
            try:ids.append(self.item(path,db)['id'])
            except (OSError,ValueError) as exc:
                self.unavailable(db,t,None,path,str(exc))
        if not ids and not p['paths']:
            ids=[r["id"] for r in select_pending(db,self.filters,p.get('scope'))]
        ids=list(dict.fromkeys(ids))
        t['total']=len(ids)+t['done']
        if not ids:
            phase('没有可读取的声音' if t['errors'] else '范围内没有待分析的声音')
            return
        if stop():return
        native=p['model']!='clap'
        phase(('启动 GPU 并加载模型…' if t['device']=='cuda' else '加载本地模型…') if not self.models.ready(p) else '准备分析…')
        model,t['device']=self.models.open(p)
        with db:db.execute("UPDATE analysis_runs SET device=? WHERE id=?",(t['device'],t['id']))
        window=30 if p['profile']=='continuous' else 10
        for fid in ids:
            if stop():break
            row=db.execute("SELECT id,stamp,path,kind,state FROM files WHERE id=? AND missing=0",(fid,)).fetchone()
            if not row:
                self.unavailable(db,t,fid,'#'+str(fid),'素材不在当前索引中')
                continue
            path=row['path']
            phase(Path(path).name)
            err=warning=guess=mat=alt=''
            count=0
            started=time.monotonic()
            before_pause=paused()
            try:
                meta,x=read_audio(path,stop,window=window,native=native)
                if stop():break
                v,count=vectors(path,x,meta[0],model,p['profile'],native,stop)
                guess,mat,alt,margin=model.classify(v,row['kind'],p['caution'])
                warning=meta[-1]
            except InterruptedError:break
            except Exception as e:err=str(e)
            if stop():break
            with db:
                if err:
                    db.execute("UPDATE files SET state=-1,error=? WHERE id=? AND stamp=? AND state!=1",(err,fid,row['stamp']))
                    t['errors']+=1
                else:
                    ok=db.execute("""UPDATE files SET seconds=?,rate=?,channels=?,encoding=?,peak=?,warning=?,
                        guess=?,candidate=?,alt=?,margin=?,analysis_model=?,state=1,error=NULL WHERE id=? AND stamp=?""",
                        (*meta,guess,mat,alt,margin,p['model'],fid,row['stamp']))
                    if not ok.rowcount:raise ValueError("索引发生变化，请重新选择文件")
                    if native:
                        if v is None:db.execute('DELETE FROM model_vectors WHERE fid=? AND model=?',(fid,p['model']))
                        else:db.execute('INSERT OR REPLACE INTO model_vectors VALUES(?,?,?,?)',(fid,p['model'],row['stamp'],v.astype('float16').tobytes()))
                    elif v is None:db.execute('DELETE FROM vectors WHERE id=?',(fid,))
                    else:db.execute('INSERT OR REPLACE INTO vectors VALUES(?,?)',(fid,v.astype('float16').tobytes()))
                    t['work']+=max(0.,time.monotonic()-started-(paused()-before_pause))
                    t['timed']+=1
                t['done']+=1
                db.execute("INSERT INTO analysis_log(run,fid,path,at,label,material,candidates,warning,error,windows) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (t['id'],fid,path,time.time(),guess,mat,alt,warning,err,count))
                db.execute("UPDATE analysis_runs SET done=?,total=?,errors=?,detail=? WHERE id=?",
                    (t['done'],t['total'],t['errors'],t['detail'],t['id']))
            updated=dict(db.execute("SELECT * FROM files WHERE id=?",(fid,)).fetchone())
            self.send(event='analyzed',row=updated,previous=row['state'],windows=count,**self.status(t))
