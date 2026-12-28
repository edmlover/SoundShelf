"""Local JSON-lines bridge. No network listeners. Long operations run off the transport thread."""
import sounddevice as sd
import library
import discovery
import reference_audio
import spectral
import personal_store
import music_store
import project_usage
import dependencies
import layer_mix
import preference
import sys, json, threading, time, sqlite3, ctypes
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from catalog import DATA, connect, scan, register, identify, pack_name, FX, MUSIC, FORMATS
from soundcore import Transport, render_wav, overview
from analyze import rank_similar
from tasks import TaskQueue

write_lock = threading.Lock()
halt=threading.Event()
audio=Transport()
current_wave=0
current_spectrum=0
current_query=0
current_finder=0
current_discovery=0
discovery_pool=ThreadPoolExecutor(1)
personal_pool=ThreadPoolExecutor(1)
personal_lock=threading.Lock()
personal_stop=None
learning_enabled=False
searching=threading.Event()
maintenance=threading.Event()
cancel_maintenance=threading.Event()
exclusive={"depPreview","depApply","depArchive","movePreview","moveApply","backupCatalog","restoreCatalog","duplicateReport","fingerprint"}
db=None
readers=ThreadPoolExecutor(1)
peaks=ThreadPoolExecutor(2)
details=ThreadPoolExecutor(1)
clips=ThreadPoolExecutor(1)

def send(**data):
    with write_lock:
        print(json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False),flush=True)

def finish(token):
    if token==audio.token:
        audio.playing=False
        send(event="ended",path=audio.track,playId=audio.play_id,underflows=audio.underruns)

audio.on_end=finish
audio.on_error=lambda p,e:send(event="failure",error=e)

def ticker():
    listened=None
    last_path,last_time=None,0.
    while not halt.wait(.022 if audio.playing else .035):
        if audio.playing:
            token,path=audio.token,audio.track
            t=audio.timing()
            if t and token==audio.token:
                send(event="position",path=path,**t)
                if token!=listened and audio.clock and time.perf_counter()>=audio.clock[1]:
                    listened=token
                    if learning_enabled and not maintenance.is_set():
                        now=time.monotonic()
                        if path!=last_path or now-last_time>=1.:
                            readers.submit(record_play,path)
                        last_path,last_time=path,now
                    else:last_path=None

def record_play(path):
    if not learning_enabled or maintenance.is_set() or halt.is_set():return
    try:request('recordBehavior',dict(kind='plays',paths=[path]),0)
    except sqlite3.Error:pass

def filters(p):
    cond=["missing=0"]
    args=[]
    for key in ("kind","root","pack","category","material"):
        if p.get(key):
            cond.append(key+"=?")
            args.append(p[key])
    for term in p.get("text","").split()[:12]:
        cond.append("instr(lower(path||' '||category||' '||material||' '||tags),lower(?))>0")
        args.append(term)
    if p.get("favorites"): cond.append("rating>=4")
    if p.get("status"):
        grade="(SELECT grade FROM quality_reports q WHERE q.fid=files.id AND q.stamp=files.stamp AND q.size=files.size)"
        cond.append({"done":"state=1","todo":"state=0","good":f"coalesce({grade}='clean',state=1 AND warning='')",
                     "bad":f"coalesce({grade} IN ('risk','review'),state=-1 OR warning!='')",
                     "checked":f"{grade} IS NOT NULL",
                     "liked":"id IN (SELECT fid FROM preferences WHERE vote=1)",
                     "disliked":"id IN (SELECT fid FROM preferences WHERE vote=-1)"}[p["status"]])
    music_store.add_filters(p.get("music"),cond,args)
    return " AND ".join(cond),args

def find_quick(text):
    # The floating search must never replace the main browser's paged snapshot.
    if not text.strip(): return dict(rows=[],total=0)
    cond,args=filters({"text":text})
    for location in library.locations(db):
        if not location["online"]:
            cond+=" AND root!=?"
            args.append(location["path"])
    rows=list(map(dict,db.execute("""
        SELECT files.*, matched.n FROM files JOIN (
            SELECT id, count(*) OVER () AS n FROM files WHERE """+cond+"""
            ORDER BY rating DESC, (instr(lower(name),lower(?))>0) DESC,
                     state DESC, name COLLATE NOCASE, id LIMIT 50
        ) matched ON files.id=matched.id
        ORDER BY rating DESC, (instr(lower(name),lower(?))>0) DESC,
                 state DESC, name COLLATE NOCASE, files.id
    """,[*args,text,text])))
    return dict(rows=rows,total=rows[0]["n"] if rows else 0)

def find(p):
    cond,args=filters(p)
    join=""
    order={"bpm":"coalesce((SELECT bpm FROM music_reports WHERE fid=files.id AND stamp=files.stamp AND size=files.size),999),name COLLATE NOCASE","name":"name COLLATE NOCASE","stars":"rating DESC","short":"seconds IS NULL,seconds","new":"stamp DESC"}.get(p.get("order"),"state DESC,(mat IN ('玻璃','木头','石头')) DESC,name COLLATE NOCASE")
    if p.get("ref") or p.get("order")=="taste":
        try:
            rank_similar(db,p.get("ref"),p.get("model") or "clap")
        except Exception:
            db.rollback()
            raise
        join=" JOIN ranked USING(id)"
        order="score DESC"
        if p.get("ref"):
            cond+=" AND files.id!=?"
            args.append(p["ref"])
    sql=" FROM files"+join+" WHERE "+cond
    offset=int(p.get("offset",0))
    total=None
    if not offset:
        # Pin the order, not the metadata. Analyses can change state and sort
        # keys while the user reads later pages. Only one list is active.
        with db:
            db.execute("CREATE TEMP TABLE IF NOT EXISTS visible(fid INTEGER)")
            db.execute("DELETE FROM visible")
            total=db.execute("INSERT INTO visible SELECT files.id"+sql+" ORDER BY "+order+",files.id",args).rowcount
    rows=db.execute("""SELECT files.*,q.grade techGrade,q.score techScore,coalesce(t.vote,0) vote,
                       m.bpm,m.tonal,m.form,m.checked musicChecked,json_extract(m.report,'$.seconds') musicSeconds,m.overrides!='{}' musicEdited
                       FROM visible AS v JOIN files ON files.id=v.fid
                       LEFT JOIN quality_reports q ON q.fid=files.id AND q.size=files.size AND q.stamp=files.stamp
                       LEFT JOIN preferences t ON t.fid=files.id
                       LEFT JOIN music_reports m ON m.fid=files.id AND m.size=files.size AND m.stamp=files.stamp
                       WHERE v.rowid>? ORDER BY v.rowid LIMIT 100""",(offset,))
    return dict(rows=list(map(dict,rows)),total=total)

def item(path,db=None):
    if db is None: db=globals()["db"]
    row=db.execute("SELECT * FROM files WHERE path=?",(path,)).fetchone()
    if row and not row["missing"]: return dict(row)
    # Browsing a previously unseen file does not require indexing the rest of its drive.
    f=Path(path)
    for root,kind,depth in db.execute("SELECT * FROM roots"):
        if f.is_relative_to(root) and f.suffix.lower() in FORMATS and f.is_file():
            s=f.stat()
            parts=f.parent.relative_to(root).parts
            cat,mat=identify(f.name,parts,kind)
            pack=pack_name(root,parts,depth)
            with db:
                if row and (row["size"],row["stamp"])==(s.st_size,s.st_mtime_ns):
                    db.execute("UPDATE files SET missing=0 WHERE id=?",(row["id"],))
                    return dict(db.execute("SELECT * FROM files WHERE id=?",(row["id"],)).fetchone())
                if row:
                    db.execute("DELETE FROM library_keys WHERE fid=?",(row["id"],))
                    db.execute("DELETE FROM preferences WHERE fid=?",(row["id"],))
                    db.execute("UPDATE project_deps SET fid=NULL,via='changed',digest=NULL WHERE fid=?",(row["id"],))
                    db.execute("DELETE FROM project_refs WHERE fid=?",(row["id"],))
                    db.execute("DELETE FROM music_reports WHERE fid=?",(row["id"],))
                    db.execute("DELETE FROM quality_reports WHERE fid=?",(row["id"],))
                    db.execute("DELETE FROM vectors WHERE id=?",(row["id"],))
                    db.execute("DELETE FROM model_vectors WHERE fid=?",(row["id"],))
                db.execute("""INSERT INTO files(path,root,name,pack,kind,size,stamp,cat,mat,seen)
                    VALUES(?,?,?,?,?,?,?,?,?,0) ON CONFLICT(path) DO UPDATE SET missing=0,state=0,
                    stamp=excluded.stamp,size=excluded.size,guess='',candidate='',alt='',warning=NULL,seconds=NULL,
                    rate=NULL,channels=NULL,encoding=NULL,peak=NULL,margin=NULL,error=NULL,analysis_model='clap'""",
                    (path,root,f.name,pack,kind,s.st_size,s.st_mtime_ns,cat,mat))
            return dict(db.execute("SELECT * FROM files WHERE path=?",(path,)).fetchone())
    raise ValueError("文件不在已连接的目录中")

def request(method,p,seq):
    global db,learning_enabled
    if not db: db=connect()
    if method=="devices":
        hosts=sd.query_hostapis()
        return [dict(id=i,name=d["name"],host=hosts[d["hostapi"]]["name"],rate=int(d["default_samplerate"]))
                for i,d in enumerate(sd.query_devices()) if d["max_output_channels"]]
    if method=="history":return queue.history(db,p)
    if method in ("musicInfo","musicSave"):
        row=item(p["path"])
        if method=="musicSave":return music_store.save(db,row,p["overrides"])
        return music_store.info(db,row)
    if method=="musicHints":
        paths=p["paths"]
        if not paths or len(paths)>250:return []
        sql="""SELECT f.path,m.bpm,m.tonal,m.form,m.checked musicChecked,m.overrides!='{}' musicEdited
               FROM files f JOIN music_reports m ON m.fid=f.id AND m.stamp=f.stamp AND m.size=f.size
               WHERE f.missing=0 AND f.path IN ("""+",".join("?" for _ in paths)+")"
        return list(map(dict,db.execute(sql,paths)))
    if method=="musicCount":
        return music_store.pending(db,filters,p["scope"],count=True)
    if method=="depInspect":return dependencies.inspect(db,p["code"])
    if method=="projectSync":return project_usage.sync(db)
    if method=="projectOptions":return project_usage.configure(db,p)
    if method=="projectState":return project_usage.state(db)
    if method=="projectFiles":
        return list(map(dict,db.execute("""SELECT f.path,r.items FROM project_refs r JOIN files f ON r.fid=f.id
          WHERE r.project=? AND f.missing=0 ORDER BY r.items DESC,f.name""",(p["code"],))))
    if method=="personalState":
        return personal_store.state(db,item(p['path']) if p.get('path') else None)
    if method=="saveVote":
        return personal_store.vote(db,item(p['path']),p['vote'])
    if method=="changeLearning":
        if p.get("reset") is True:project_usage.configure(db,dict(action="clear"))
        result=personal_store.configure(db,p)
        learning_enabled=result['behavior']
        return result
    if method=="recordBehavior":
        return personal_store.count(db,p['kind'],p['paths']) if learning_enabled else 0
    if method=="estimate":return queue.estimate(db,p)
    if method=="roots":return library.locations(db)
    if method=="libraries":return library.overview(db)
    if method=="transfer":return library.pending(db,p.get("ack"))
    if method in exclusive:
        def progress(done,total):
            send(event="libraryProgress",done=done,total=total)
        def cancelled():return cancel_maintenance.is_set() or halt.is_set()
        if method in ("depPreview","depApply","depArchive"):
            handler={"depPreview":dependencies.preview,"depApply":dependencies.apply,"depArchive":dependencies.archive}[method]
            return handler(db,p,progress,cancelled)
        dependencies.invalidate()
        if method=="backupCatalog":return library.backup(db,p["state"],"manual")
        if method=="restoreCatalog":
            result=library.restore(db,p["name"],p["state"])
            project_usage.disable()
            learning_enabled=False
        elif method=="duplicateReport":
            return library.duplicates(db,p["old"],progress,cancelled)
        elif method=="fingerprint":
            return library.fingerprint(db,p["old"],progress,cancelled)
        else:
            if method=="moveApply" and not p.get("token"):raise ValueError("请先预览迁移")
            if method=="movePreview":p.pop("token",None)
            try:result=library.relocate(db,p,progress,cancelled)
            finally:db.execute("DROP TABLE IF EXISTS temp.relink")
        if method!="movePreview":
            reference_cache.clear()
            with cache_lock:
                cache.clear()
                spectrum_cache.clear()
        return result
    if method=="summary":
        stats=dict(db.execute("SELECT count(*) total,coalesce(sum(state=1),0) done,coalesce(sum(rating>=4),0) stars FROM files WHERE missing=0").fetchone())
        stats["packs"]=list(map(dict,db.execute("SELECT pack,root,kind,count(*) n FROM files WHERE missing=0 GROUP BY pack,root ORDER BY n DESC")))
        for key in ("category","material"):
            stats[key]=[r[0] for r in db.execute(f"SELECT DISTINCT {key} FROM files WHERE missing=0 ORDER BY 1")]
        return stats
    if method in ("query","finderQuery"):
        quick=method=="finderQuery"
        def cancelled(): return seq!=(current_finder if quick else current_query)
        if cancelled(): return None
        db.set_progress_handler(lambda: int(cancelled() or halt.is_set()),5000)
        try: return find_quick(p["text"]) if quick else find(p)
        except sqlite3.OperationalError:
            if cancelled(): return None
            raise
        finally: db.set_progress_handler(None,0)
    if method=="item": return personal_store.decorate(db,item(p["path"]))
    if method=="update":
        values={k:str(p[k])[:512].strip() for k in ("custom","fixed","tags") if k in p}
        if "rating" in p: values["rating"]=max(0,min(5,int(p["rating"])))
        with db:
            db.execute("UPDATE files SET "+",".join(k+"=?" for k in values)+" WHERE id=?",[*values.values(),p["id"]])
        return personal_store.decorate(db,dict(db.execute("SELECT * FROM files WHERE id=?",(p["id"],)).fetchone()))
    if method=="add":
        root=register(db,p["path"],p["kind"],int(p["depth"]))
        return root
    if method=="remove":
        if queue.busy(): raise ValueError("请先停止后台任务")
        with db:
            for sql in ["DELETE FROM vectors WHERE id IN (SELECT id FROM files WHERE root=?)",
                        "DELETE FROM preferences WHERE fid IN (SELECT id FROM files WHERE root=?)",
                        "UPDATE project_deps SET fid=NULL,via='changed',digest=NULL WHERE fid IN (SELECT id FROM files WHERE root=?)",
                        "DELETE FROM project_refs WHERE fid IN (SELECT id FROM files WHERE root=?)",
                        "DELETE FROM music_reports WHERE fid IN (SELECT id FROM files WHERE root=?)",
                        "DELETE FROM quality_reports WHERE fid IN (SELECT id FROM files WHERE root=?)",
                        "DELETE FROM library_keys WHERE fid IN (SELECT id FROM files WHERE root=?)",
                        "DELETE FROM model_vectors WHERE fid IN (SELECT id FROM files WHERE root=?)",
                        "DELETE FROM files WHERE root=?","DELETE FROM roots WHERE path=?"]:
                db.execute(sql,(p["path"],))
        return True
    raise ValueError("未知操作")

queue=TaskQueue(send,filters,item)

reference_cache={}
def encode_reference(path,p,info,cancelled):
    key=(p['model'],path,info.st_size,info.st_mtime_ns,info.st_ctime_ns)
    if key in reference_cache:
        return reference_cache[key],True
    if p['model']!='clap' and not p.get('modelPath'):
        return None,False  # Ask the host to verify the optional runtime only when needed.
    # Reuse the single analysis worker. The lock only protects submission, never inference.
    with queue.lock:
        if queue.pending or queue.warming:
            raise ValueError("正在分析或预热，请待任务结束后再提取新参考音频。已分析的参考和中文搜索仍可使用")
        task=queue.pool.submit(reference_audio.encode,path,p['model'],queue.models,p,cancelled)
    result=task.result()
    after=Path(path).stat()
    if (info.st_size,info.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
        raise ValueError("参考文件已改变，请重新搜索")
    if len(reference_cache)>=8:reference_cache.pop(next(iter(reference_cache)))
    reference_cache[key]=result
    return result,False

def discover(seq,p):
    def stop():return halt.is_set() or current_discovery!=seq
    def progress(phase,done,total):
        if not stop():send(event='discoveryProgress',phase=phase,done=done,total=total)
    try:
        if stop():raise InterruptedError
        conn=sqlite3.connect((DATA/'catalog.db').as_uri()+'?mode=ro',uri=True)
        try:
            conn.row_factory=sqlite3.Row
            conn.set_progress_handler(lambda:int(stop()),4000)
            conn.execute('BEGIN')
            result=discovery.search(conn,p,encode_reference,stop,progress)
        finally:
            conn.close()
        if stop():raise InterruptedError
        send(seq=seq,result=result)
    except Exception as exc:
        if stop() or isinstance(exc,InterruptedError):send(seq=seq,result=dict(cancelled=True))
        else:send(seq=seq,error=str(exc))
    finally:
        with discovery_lock:
            if current_discovery in (seq, -seq):searching.clear()

discovery_lock=threading.Lock()

def run_personal(seq,method,p,stop):
    global personal_stop
    last=0.
    def cancelled():return halt.is_set() or stop.is_set()
    def progress(done,total):
        nonlocal last
        now=time.monotonic()
        if not cancelled() and (now-last>.10 or done==total):
            send(event='personalProgress',done=done,total=total)
            last=now
    try:
        if cancelled():raise InterruptedError
        mode='ro' if method=='recommend' else 'rw'
        conn=sqlite3.connect((DATA/'catalog.db').as_uri()+'?mode='+mode,uri=True)
        try:
            conn.row_factory=sqlite3.Row
            conn.set_progress_handler(lambda:int(cancelled()),4000)
            if method=='recommend':
                conn.execute('BEGIN')
                result=preference.recommend(conn,dict(p,behavior=personal_store.enabled(conn),useProjects=project_usage.options(conn)["learn"]),cancelled,progress)
                for row in result['rows']:
                    row['vote']=personal_store.vote_for(conn,row['id'])
                    row['quality']=personal_store.report_for(conn,row)
            elif method=='qualityBatch':
                result=personal_store.check_batch(conn,p['paths'],cancelled,progress,item)
            else:
                result=personal_store.check_file(conn,p['path'],cancelled,progress)
        finally:conn.close()
        if cancelled():raise InterruptedError
        response=dict(result=result)
    except Exception as exc:
        response=(dict(result=dict(cancelled=True)) if cancelled() or isinstance(exc,InterruptedError)
                  else dict(error=str(exc) or '本地检查失败'))
    with personal_lock:
        if personal_stop is stop:personal_stop=None
    send(seq=seq,**response)

cache={}
spectrum_cache={}
cache_lock=threading.Lock()
cache_limit=96
def waveform(path,seq):
    if seq!=current_wave: return
    key=(path,Path(path).stat().st_mtime_ns)
    with cache_lock:
        if key in cache:return cache[key]
    data=overview(path,lambda:seq!=current_wave or halt.is_set())
    if data is None: return
    (duration,rate,ch,encoding),bars=data
    result=dict(seconds=duration,rate=rate,channels=ch,encoding=encoding,bars=bars.round(6).tolist())
    with cache_lock:
        if cache_limit and seq==current_wave:
            if len(cache)>=cache_limit:cache.pop(next(iter(cache)),None)
            cache[key]=result
    return result

def spectrum(path,seq):
    def stale():return seq!=current_spectrum or halt.is_set()
    if stale():return None
    info=Path(path).stat()
    key=(path,info.st_size,info.st_mtime_ns)
    with cache_lock:
        if key in spectrum_cache:
            data=spectrum_cache.pop(key)
            spectrum_cache[key]=data
            return data
    result=spectral.inspect(path,stale)
    if result is None or stale():return None
    with cache_lock:
        limit=min(12,cache_limit)
        if limit and not stale():
            while len(spectrum_cache)>=limit:spectrum_cache.pop(next(iter(spectrum_cache)))
            spectrum_cache[key]=result
    return result

def call(seq,fn,*args):
    try: send(seq=seq,result=fn(*args))
    except Exception as e:
        send(seq=seq,error=str(e))

def maintain(seq,method,p):
    try:
        result=request(method,p,seq)
    except Exception as e:
        maintenance.clear()
        send(seq=seq,error=str(e))
    else:
        maintenance.clear()
        send(seq=seq,result=result)

def main():
    global current_wave,current_spectrum,current_query,current_finder,current_discovery,cache_limit
    global personal_stop,learning_enabled
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    queue.ensure()
    learning_enabled=personal_store.enabled(queue.conn)
    threading.Thread(target=ticker,daemon=True).start()
    for line in sys.stdin:
        msg=json.loads(line)
        seq,method,p=msg["seq"],msg["method"],msg["data"]
        try:
            if method=="exit": break
            if method=="cancelPersonal":
                with personal_lock:
                    if personal_stop:personal_stop.set()
                send(seq=seq,result=True)
                continue
            if method in ('recommend','quality','qualityBatch'):
                if maintenance.is_set():raise ValueError("素材库维护中，请稍后再试")
                with personal_lock:
                    if personal_stop:personal_stop.set()
                    personal_stop=threading.Event()
                personal_pool.submit(run_personal,seq,method,p,personal_stop)
                continue
            if method=="cancelDiscovery":
                with discovery_lock:current_discovery=-abs(current_discovery)
                send(seq=seq,result=True)
                continue
            if method=="discover":
                if maintenance.is_set():raise ValueError("素材库维护中，请稍后再试")
                with discovery_lock:
                    current_discovery=seq
                    searching.set()
                discovery_pool.submit(discover,seq,p)
                continue
            if method=="stopMaintenance":
                cancel_maintenance.set()
                send(seq=seq,result=True)
                continue
            if method=="waveCache":
                with cache_lock:
                    cache_limit=max(0,min(512,int(p.get("limit",96))))
                    if p.get("clear"):
                        cache.clear()
                        spectrum_cache.clear()
                    while len(cache)>cache_limit:cache.pop(next(iter(cache)),None)
                    while len(spectrum_cache)>min(cache_limit,12):spectrum_cache.pop(next(iter(spectrum_cache)))
                    send(seq=seq,result=len(cache))
                continue
            if maintenance.is_set() and method in exclusive|{"job","remove","add","item","update","warm","depInspect","projectSync","projectOptions","projectState","projectFiles","musicSave","musicInfo","musicCount","personalState","changeLearning","saveVote","recordBehavior"}:
                raise ValueError("素材库维护中，请稍后再试")
            if method in exclusive|{'remove'} and personal_stop:
                raise ValueError("请等待推荐或技术检查结束，或先取消任务")
            if method in exclusive:
                if searching.is_set():raise ValueError("请等待智能搜索结束或先取消")
                if queue.busy():raise ValueError("请等待所有分析、扫描任务结束，或先停止任务")
                maintenance.set()
                cancel_maintenance.clear()
                if method in ("moveApply","restoreCatalog"):
                    current_wave=seq
                    current_spectrum=seq
                    audio.stop()
                readers.submit(maintain,seq,method,p)
                continue
            if method=="wave":
                current_wave=seq
                current_spectrum=seq
                peaks.submit(call,seq,waveform,p["path"],seq)
                continue
            if method in ("spectrum","cancelSpectrum"):
                current_spectrum=seq
                if method=="cancelSpectrum":send(seq=seq,result=True)
                else:details.submit(call,seq,spectrum,p["path"],seq)
                continue
            if method=="layerMix":
                if maintenance.is_set():raise ValueError("请等待库维护结束")
                clips.submit(call,seq,layer_mix.render,p["layers"],p["mode"],halt.is_set)
                continue
            if method=="clip":
                clips.submit(call,seq,lambda path,a,b:str(render_wav(path,a,b)),p["path"],p["a"],p["b"])
                continue
            if method=="drag":
                # A delayed dragstart may arrive after release. Never enter OLE without a button.
                send(seq=seq,result=bool(ctypes.windll.user32.GetAsyncKeyState(1) & 0x8000))
                continue
            elif method=="play":
                audio.stop()
                audio.track=p["path"]
                audio.play_id=p.get("playId",0)
                audio.device=p.get("device")
                audio.latency=min(.4,max(.012,float(p.get("latency",60))/1000))
                audio.gain=p["gain"]
                audio.loop=p["loop"]
                speed=max(.5,min(2.,float(p.get("speed",1.))))
                pitch=max(-12.,min(12.,float(p.get("pitch",0.))))
                audio.play(p["start"],p["end"],p["a"],speed=speed,pitch=pitch)
            elif method=="stop": audio.stop()
            elif method=="volume": audio.gain=p["gain"]
            elif method=="loop": audio.loop=p["loop"]
            elif method in ("cancel","pause","resume"):
                queue.control(method,p.get("id"))
            elif method=="job":
                result=queue.submit(p)
                send(seq=seq,result=result)
                continue
            elif method=="warm":
                queue.warm(p)
            else:
                if method=="query": current_query=seq
                if method=="finderQuery": current_finder=seq
                readers.submit(call,seq,request,method,p,seq)
                continue
            send(seq=seq,result=True)
        except Exception as e: send(seq=seq,error=str(e))
    audio.stop()
    halt.set()
    discovery_pool.shutdown(wait=True)
    personal_pool.shutdown(wait=True)
    queue.shutdown()

if __name__=="__main__": main()
