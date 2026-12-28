"""Local feedback, optional counters and source-bound technical reports."""
import json
import time
from pathlib import Path

import quality
import music_store


def enabled(db):
    return bool(db.execute("SELECT 1 FROM learning_options WHERE id=1 AND enabled=1").fetchone())


def vote_for(db, fid):
    row = db.execute("SELECT vote FROM preferences WHERE fid=?", (fid,)).fetchone()
    return row[0] if row else 0


def report_for(db, row, verify=False):
    if verify:
        try:
            s = Path(row['path']).stat()
        except OSError:
            return quality.summary({})
        if (s.st_size,s.st_mtime_ns)!=(row['size'],row['stamp']):
            return quality.summary({})
    record = db.execute("SELECT report FROM quality_reports WHERE fid=? AND size=? AND stamp=?",
                        (row['id'],row['size'],row['stamp'])).fetchone()
    if record:
        return json.loads(record[0])
    return quality.summary(row)


def decorate(db,row):
    row.update(music_store.fields(db,row))
    row['vote']=vote_for(db,row['id'])
    q=report_for(db,row)
    row.update(techGrade=q['grade'],techScore=q['score'] if q['full'] else None)
    return row


def state(db,row=None):
    totals = db.execute("""SELECT count(*) FILTER (WHERE vote!=0),
                           coalesce(sum(plays+baskets+drags),0) FROM preferences""").fetchone()
    return dict(behavior=enabled(db),votes=totals[0],events=totals[1],
                vote=vote_for(db,row['id']) if row else 0,
                quality=report_for(db,row,verify=True) if row else None)


def configure(db,p):
    with db:
        if p.get('reset') is True:
            db.execute("DELETE FROM preferences")
            db.execute("DELETE FROM learning_options")
        elif isinstance(p.get('behavior'),bool):
            db.execute("INSERT OR REPLACE INTO learning_options VALUES(1,?)",(int(p['behavior']),))
        else:
            raise ValueError('请选择行为学习开关或重置')
    return state(db)


def vote(db, row, value):
    if value not in (-1,0,1):
        raise ValueError('请选择喜欢、少推荐或撤销')
    with db:
        cursor=db.execute("""INSERT INTO preferences(fid,vote,size,stamp)
            SELECT id,?,size,stamp FROM files WHERE id=? AND path=? AND missing=0 AND stamp=? AND size=?
            ON CONFLICT(fid) DO UPDATE SET vote=excluded.vote,size=excluded.size,stamp=excluded.stamp""",
            (value,row['id'],row['path'],row['stamp'],row['size']))
        if cursor.rowcount!=1:
            raise ValueError("素材已变更，请刷新目录")
        if not value:
            db.execute("DELETE FROM preferences WHERE fid=? AND vote=0 AND plays+baskets+drags=0",(row['id'],))
    return value


def count(db, kind, paths):
    if kind not in ('plays','baskets','drags') or not paths or not enabled(db):
        return 0
    # Aggregate counters only. No time series, external filenames or project identifiers.
    with db:
        return db.executemany(f"""INSERT INTO preferences(fid,{kind},size,stamp)
           SELECT id,1,size,stamp FROM files WHERE path=? AND missing=0
           AND EXISTS (SELECT 1 FROM learning_options WHERE id=1 AND enabled=1)
           ON CONFLICT(fid) DO UPDATE SET {kind}=min(999999,{kind}+1)""",
           [(path,) for path in dict.fromkeys(paths)]).rowcount


def check_file(db,path,cancelled,progress):
    if cancelled():raise InterruptedError
    row=db.execute("SELECT id,size,stamp FROM files WHERE path=? AND missing=0",(path,)).fetchone()
    if not row:
        raise ValueError('请先连接素材目录并刷新索引')
    def validate():
        try:
            stat=Path(path).stat()
        except OSError as exc:
            raise ValueError('无法读取原件，请确认文件和磁盘已连接') from exc
        if (row['size'],row['stamp'])!=(stat.st_size,stat.st_mtime_ns):
            raise ValueError('原件已改变，请刷新目录后再检查')
    validate()
    result=quality.inspect(path,cancelled,progress)
    if cancelled():raise InterruptedError
    validate()
    result['checked']=int(time.time())
    body=json.dumps(result,ensure_ascii=False,allow_nan=False)
    with db:
        inserted=db.execute("""INSERT OR REPLACE INTO quality_reports(fid,size,stamp,grade,score,checked,report)
            SELECT id,size,stamp,?,?,?,? FROM files WHERE id=? AND path=? AND size=? AND stamp=? AND missing=0""",
            (result['grade'],result['score'],result['checked'],body,row['id'],path,row['size'],row['stamp']))
        if inserted.rowcount!=1:
            raise ValueError('素材索引已变更，请重新选择')
        if cancelled():raise InterruptedError
    return result


def check_batch(db,paths,cancelled,progress,register=None):
    result=[]
    for i,path in enumerate(dict.fromkeys(paths)):
        if cancelled():raise InterruptedError
        def report(done,total):
            progress(i+done/max(total,1),len(paths))
        try:
            if register and not db.execute("SELECT 1 FROM files WHERE path=? AND missing=0",(path,)).fetchone():
                register(path,db)
            q=check_file(db,path,cancelled,report)
            result.append(dict(path=path,score=q['score'],grade=q['grade']))
        except InterruptedError:
            raise
        except (ValueError,OSError,RuntimeError) as exc:
            result.append(dict(path=path,error=str(exc)))
        progress(i+1,len(paths))
    return dict(rows=result)
