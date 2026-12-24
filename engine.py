"""Local JSON-lines bridge. No network listeners. Long operations run off the transport thread."""
import sounddevice as sd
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
current_query=0
db=None
readers=ThreadPoolExecutor(1)
peaks=ThreadPoolExecutor(2)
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
    while not halt.wait(.022 if audio.playing else .035):
        if audio.playing:
            t=audio.timing()
            if t:send(event="position",path=audio.track,**t)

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
        cond.append({"done":"state=1","todo":"state=0","good":"state=1 AND warning=''","bad":"(state=-1 OR warning!='')"}[p["status"]])
    return " AND ".join(cond),args

def find(p):
    cond,args=filters(p)
    join=""
    order={"name":"name COLLATE NOCASE","stars":"rating DESC","short":"seconds IS NULL,seconds","new":"stamp DESC"}.get(p.get("order"),"state DESC,(mat IN ('玻璃','木头','石头')) DESC,name COLLATE NOCASE")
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
    rows=db.execute("""SELECT files.* FROM visible AS v JOIN files ON files.id=v.fid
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
                db.execute("""INSERT INTO files(path,root,name,pack,kind,size,stamp,cat,mat,seen)
                    VALUES(?,?,?,?,?,?,?,?,?,0) ON CONFLICT(path) DO UPDATE SET missing=0,state=0,
                    stamp=excluded.stamp,size=excluded.size,guess='',candidate='',alt='',warning=NULL,seconds=NULL""",
                    (path,root,f.name,pack,kind,s.st_size,s.st_mtime_ns,cat,mat))
            return dict(db.execute("SELECT * FROM files WHERE path=?",(path,)).fetchone())
    raise ValueError("文件不在已连接的目录中")

def request(method,p,seq):
    global db
    if not db: db=connect()
    if method=="devices":
        hosts=sd.query_hostapis()
        return [dict(id=i,name=d["name"],host=hosts[d["hostapi"]]["name"],rate=int(d["default_samplerate"]))
                for i,d in enumerate(sd.query_devices()) if d["max_output_channels"]]
    if method=="history":return queue.history(db,p)
    if method=="estimate":return queue.estimate(db,p)
    if method=="roots":
        return list(map(dict,db.execute("SELECT * FROM roots")))
    if method=="summary":
        stats=dict(db.execute("SELECT count(*) total,coalesce(sum(state=1),0) done,coalesce(sum(rating>=4),0) stars FROM files WHERE missing=0").fetchone())
        stats["packs"]=list(map(dict,db.execute("SELECT pack,root,kind,count(*) n FROM files WHERE missing=0 GROUP BY pack,root ORDER BY n DESC")))
        for key in ("category","material"):
            stats[key]=[r[0] for r in db.execute(f"SELECT DISTINCT {key} FROM files WHERE missing=0 ORDER BY 1")]
        return stats
    if method=="query":
        if seq!=current_query: return None
        db.set_progress_handler(lambda: int(seq!=current_query or halt.is_set()),5000)
        try: return find(p)
        except sqlite3.OperationalError:
            if seq!=current_query: return None
            raise
        finally: db.set_progress_handler(None,0)
    if method=="item": return item(p["path"])
    if method=="update":
        values={k:str(p[k])[:512].strip() for k in ("custom","fixed","tags") if k in p}
        if "rating" in p: values["rating"]=max(0,min(5,int(p["rating"])))
        with db:
            db.execute("UPDATE files SET "+",".join(k+"=?" for k in values)+" WHERE id=?",[*values.values(),p["id"]])
        return dict(db.execute("SELECT * FROM files WHERE id=?",(p["id"],)).fetchone())
    if method=="add":
        root=register(db,p["path"],p["kind"],int(p["depth"]))
        return root
    if method=="remove":
        if queue.busy(): raise ValueError("请先停止后台任务")
        with db:
            for sql in ["DELETE FROM vectors WHERE id IN (SELECT id FROM files WHERE root=?)",
                        "DELETE FROM model_vectors WHERE fid IN (SELECT id FROM files WHERE root=?)",
                        "DELETE FROM files WHERE root=?","DELETE FROM roots WHERE path=?"]:
                db.execute(sql,(p["path"],))
        return True
    raise ValueError("未知操作")

queue=TaskQueue(send,filters,item)

cache={}
def waveform(path,seq):
    if seq!=current_wave: return
    key=(path,Path(path).stat().st_mtime_ns)
    if key in cache: return cache[key]
    data=overview(path,lambda:seq!=current_wave or halt.is_set())
    if data is None: return
    (duration,rate,ch,encoding),bars=data
    if len(cache)>=96: cache.pop(next(iter(cache)),None)
    result=dict(seconds=duration,rate=rate,channels=ch,encoding=encoding,bars=bars.round(6).tolist())
    cache[key]=result
    return result

def call(seq,fn,*args):
    try: send(seq=seq,result=fn(*args))
    except Exception as e:
        send(seq=seq,error=str(e))

def main():
    global current_wave,current_query
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    queue.ensure()
    threading.Thread(target=ticker,daemon=True).start()
    for line in sys.stdin:
        msg=json.loads(line)
        seq,method,p=msg["seq"],msg["method"],msg["data"]
        try:
            if method=="exit": break
            if method=="wave":
                current_wave=seq
                peaks.submit(call,seq,waveform,p["path"],seq)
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
                audio.play(p["start"],p["end"],p["a"])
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
                readers.submit(call,seq,request,method,p,seq)
                continue
            send(seq=seq,result=True)
        except Exception as e: send(seq=seq,error=str(e))
    audio.stop()
    halt.set()
    queue.shutdown()

if __name__=="__main__": main()
