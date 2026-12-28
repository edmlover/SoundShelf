"""Repoint known files without moving media or rebuilding the audio index."""
import hashlib
import json
from pathlib import Path
import sqlite3
import stat
import time
import uuid

from catalog import DATA, pack_name, ensure_personal

STORE = DATA / "Backups"
COLUMNS = ("basket", "open", "recent")


def state_json(state):
    if not isinstance(state, dict) or not all(isinstance(state.get(k), list) for k in COLUMNS):
        raise ValueError("无法读取本机收藏和浏览状态")
    payload={k:state[k] for k in COLUMNS}
    if isinstance(state.get("shelves"),list):payload["shelves"]=state["shelves"]
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def transfer(db, state):
    # The renderer acknowledges the saved paths after writing all three keys.
    # A crash between SQL commit and acknowledgement replays this at startup.
    db.execute("CREATE TABLE IF NOT EXISTS library_transfer(token TEXT, payload TEXT)")
    db.execute("DELETE FROM library_transfer")
    db.execute("INSERT INTO library_transfer VALUES(?,?)", (uuid.uuid4().hex, state_json(state)))


def pending(db, ack=None):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='library_transfer'").fetchone():
        return None
    if ack:
        with db:
            db.execute("DELETE FROM library_transfer WHERE token=?", (ack,))
        return None
    row = db.execute("SELECT token,payload FROM library_transfer").fetchone()
    if row:
        return dict(token=row[0], state=json.loads(row[1]))


def snapshots():
    if not STORE.is_dir():
        return []
    files = []
    for file in STORE.glob("Shelf-*.db"):
        if file.is_symlink() or not file.is_file():
            continue
        info = file.stat()
        files.append(dict(name=file.name, size=info.st_size, at=info.st_mtime))
    return sorted(files, key=lambda x: x["at"], reverse=True)


def backup(db, state, reason):
    STORE.mkdir(parents=True, exist_ok=True)
    name = time.strftime("Shelf-%Y%m%d-%H%M%S-") + reason + "-" + uuid.uuid4().hex[:8] + ".db"
    part = STORE / (name + ".part")
    try:
        copy = sqlite3.connect(part)
        try:
            db.backup(copy)
            copy.execute("PRAGMA journal_mode=DELETE")
            with copy:
                transfer(copy, state)
            if copy.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("备份完整性校验失败")
        finally:
            copy.close()
        part.replace(STORE / name)
    finally:
        part.unlink(missing_ok=True)
    return name


def restore(db, name, state):
    if name not in {x["name"] for x in snapshots()}:
        raise ValueError("请选择应用生成的索引备份")
    source = sqlite3.connect((STORE / name).as_uri() + "?mode=ro", uri=True)
    try:
        if source.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("备份已损坏，未更改当前索引")
        if source.execute("SELECT 1 FROM sqlite_master WHERE type='trigger'").fetchone():
            raise ValueError("备份结构不受支持")
        for sql in ("SELECT id,path,root,analysis_model,missing FROM files LIMIT 0",
                    "SELECT path,kind,depth FROM roots LIMIT 0", "SELECT id FROM analysis_runs LIMIT 0",
                    "SELECT fid FROM analysis_log LIMIT 0", "SELECT fid,model FROM model_vectors LIMIT 0",
                    "SELECT id FROM vectors LIMIT 0","SELECT fid,size,stamp,digest FROM library_keys LIMIT 0"):
            source.execute(sql)
        data = pending(source)
        if not data:
            raise ValueError("缺少素材篮快照，请选择完整备份")
        state_json(data["state"])
        previous = backup(db, state, "before-restore")
        source.backup(db)
        ensure_personal(db)
        with db:
            db.execute("DELETE FROM learning_options")
            db.execute("DELETE FROM project_options")
        db.execute("DROP TABLE IF EXISTS temp.visible")
        return dict(backup=previous)
    finally:
        source.close()


def locations(db):
    return [dict(row) | {"online": Path(row["path"]).is_dir()}
            for row in db.execute("SELECT * FROM roots ORDER BY rowid")]


def overview(db):
    rows = locations(db)
    for row in rows:
        row.update(dict(db.execute("""SELECT count(*) total,coalesce(sum(state=1),0) analyzed,
            coalesce(sum(missing),0) missing,coalesce(sum(rating>0 OR tags!='' OR custom!='' OR fixed!=''),0) edited
            FROM files WHERE root=?""", (row["path"],)).fetchone()))
        row.update(dict(db.execute("""SELECT count(*) valuable,coalesce(sum(k.fid IS NOT NULL),0) keyed
            FROM files f LEFT JOIN library_keys k ON f.id=k.fid AND f.size=k.size AND f.stamp=k.stamp
            WHERE f.root=? AND f.missing=0 AND (f.state=1 OR rating>0 OR tags!='' OR custom!='' OR fixed!=''
                OR f.id IN (SELECT fid FROM preferences WHERE vote!=0) OR f.id IN (SELECT fid FROM quality_reports) OR f.id IN (SELECT fid FROM music_reports) OR f.id IN (SELECT fid FROM project_refs))""",
            (row["path"],)).fetchone()))
    return dict(roots=rows, backups=snapshots())


def remap(state, old, new):
    def convert(raw):
        p = Path(raw)
        return str(new / p.relative_to(old)) if p.is_relative_to(old) else raw
    result = {key: list(dict.fromkeys(convert(p) for p in state[key])) for key in ("basket", "open")}
    if "shelves" in state:
        result["shelves"]=[dict(group,files=[convert(p) for p in group["files"]],
            layers=[dict(layer,path=convert(layer["path"])) for layer in group.get("layers",[])])
            for group in state["shelves"]]
    result["recent"] = [dict(x, path=convert(x["path"])) for x in state["recent"]]
    return result


def file_digest(file, size, stamp, cancelled):
    fingerprint = hashlib.sha256()
    with file.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            if cancelled():
                raise InterruptedError("已取消核对")
            fingerprint.update(chunk)
    info = file.stat()
    if (size, stamp) != (info.st_size, info.st_mtime_ns):
        raise ValueError("文件正在变动，请稍后重试  " + str(file))
    return fingerprint.digest()


def fingerprint(db, root, progress, cancelled):
    if not db.execute("SELECT 1 FROM roots WHERE path=?", (root,)).fetchone() or not Path(root).is_dir():
        raise ValueError("请连接原素材盘后再生成指纹")
    sql = """ FROM files f LEFT JOIN library_keys k ON f.id=k.fid AND f.size=k.size AND f.stamp=k.stamp
        WHERE f.root=? AND f.missing=0 AND k.fid IS NULL AND
          (f.state=1 OR rating>0 OR tags!='' OR custom!='' OR fixed!=''
            OR f.id IN (SELECT fid FROM preferences WHERE vote!=0) OR f.id IN (SELECT fid FROM quality_reports) OR f.id IN (SELECT fid FROM music_reports) OR f.id IN (SELECT fid FROM project_refs))"""
    total = db.execute("SELECT count(*)"+sql, (root,)).fetchone()[0]
    done = skipped = last = cursor = 0
    while True:
        rows = db.execute("SELECT f.id,f.path,f.size,f.stamp"+sql+" AND f.id>? ORDER BY f.id LIMIT 100",
                          (root, cursor)).fetchall()
        if not rows:break
        for cursor,path,size,stamp in rows:
            if cancelled():
                raise InterruptedError("已停止，完成的指纹会保留")
            file = Path(path)
            try:
                if not file.resolve().is_relative_to(root):
                    raise ValueError("不在库内")
                digest = file_digest(file, size, stamp, cancelled)
            except InterruptedError:
                raise
            except (OSError, ValueError):
                skipped += 1
            else:
                with db:
                    db.execute("INSERT OR REPLACE INTO library_keys VALUES(?,?,?,?)",(cursor,size,stamp,digest))
                done += 1
            if time.monotonic()-last>.18:
                progress(done+skipped,total)
                last=time.monotonic()
    return dict(done=done,skipped=skipped)


def duplicates(db, root, progress, cancelled):
    registered = db.execute("SELECT path FROM roots WHERE path=?", (root,)).fetchone()
    if not registered or not Path(root).is_dir():
        raise ValueError("请连接素材盘后再检查")
    candidates = db.execute("""SELECT path,size,stamp FROM files WHERE root=? AND missing=0 AND size IN
        (SELECT size FROM files WHERE root=? AND missing=0 AND size>0 GROUP BY size HAVING count(*)>1)
        ORDER BY size DESC,id""", (root, root)).fetchall()
    grouped, skipped, last = {}, 0, 0
    for i, (path, size, stamp) in enumerate(candidates, 1):
        if cancelled():
            raise InterruptedError("已停止重复检查")
        try:
            file = Path(path)
            info = file.stat()
            if (info.st_size, info.st_mtime_ns) != (size, stamp) or not file.resolve().is_relative_to(root):
                skipped += 1
                continue
            digest = file_digest(file, size, stamp, cancelled)
        except InterruptedError:
            raise
        except (OSError, ValueError):
            skipped += 1
            continue
        grouped.setdefault((size, digest), []).append(path)
        if time.monotonic() - last > .18:
            progress(i, len(candidates))
            last = time.monotonic()
    groups = [dict(size=k[0], paths=v[:16], count=len(v)) for k,v in grouped.items() if len(v)>1]
    return dict(groups=groups[:100], count=len(groups), candidates=len(candidates), skipped=skipped)


def match(db, params, progress, cancelled):
    """Preview and commit both check the same metadata. Never crawl unindexed directories."""
    root = db.execute("SELECT * FROM roots WHERE path=?", (params["old"],)).fetchone()
    if not root:
        raise ValueError("原目录已变更，请重新选择")
    old = Path(root["path"])
    new = Path(params["new"]).resolve(strict=True)
    if not new.is_dir() or old == new:
        raise ValueError("请选择迁移后的新根目录。原路径已上线时只需重新检测")
    for (other,) in db.execute("SELECT path FROM roots WHERE path!=?", (str(old),)):
        if new.is_relative_to(other) or Path(other).is_relative_to(new):
            raise ValueError("与已连接的素材库重叠，无法合并  " + other)
    total = db.execute("SELECT count(*) FROM files WHERE root=?", (str(old),)).fetchone()[0]
    stats = dict(total=total, same=0, changed=0, missing=0, kept=0, recheck=0, timeOnly=0, verified=0,
                 old=str(old), new=str(new), examples=[])
    digest = hashlib.sha256()
    digest.update(repr((tuple(root), str(new))).encode())
    db.execute("DROP TABLE IF EXISTS temp.relink")
    db.execute("""CREATE TEMP TABLE relink(
        fid INTEGER PRIMARY KEY, src TEXT, dst TEXT UNIQUE COLLATE NOCASE, pack TEXT,
        size INTEGER, stamp INTEGER, missing INTEGER, changed INTEGER)""")
    last = 0
    batch = []
    rows = db.execute("""SELECT id,path,f.size,f.stamp,state,missing,k.digest FROM files f
        LEFT JOIN library_keys k ON f.id=k.fid AND f.size=k.size AND f.stamp=k.stamp
        WHERE root=? ORDER BY id""", (str(old),))
    # Validate each parent once. Do not follow directory links outside the selected root.
    checked = set()
    for i, row in enumerate(rows, 1):
        if cancelled():
            raise InterruptedError("已取消核对，原索引未更改")
        relative = Path(row["path"]).relative_to(old)
        if ".." in relative.parts:
            raise ValueError("索引中存在无效相对路径")
        dest = new / relative
        size, stamp = row["size"], row["stamp"]
        try:
            parent = dest.parent
            if parent not in checked:
                if not parent.resolve().is_relative_to(new):
                    raise ValueError("目标包含指向库外的目录链接  " + str(parent))
                checked.add(parent)
            info = dest.lstat()
            if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
                raise ValueError("目标不是普通音频文件  " + str(dest))
            size, stamp = info.st_size, info.st_mtime_ns
            status = "same" if (size, stamp) == (row["size"], row["stamp"]) else "changed"
        except (FileNotFoundError, NotADirectoryError):
            status = "missing"
        if params.get("verify") and status == "changed" and size == row["size"]:
            original = Path(row["path"])
            known = row["digest"]
            if known is None and original.is_file() and original.resolve().is_relative_to(old):
                src = original.stat()
                if (src.st_size, src.st_mtime_ns) == (size, row["stamp"]):
                    known = file_digest(original, size, row["stamp"], cancelled)
            if known is not None and file_digest(dest, size, stamp, cancelled) == known:
                status = "same"
                stats["verified"] += 1
        stats[status] += 1
        stats["timeOnly"] += int(status == "changed" and size == row["size"])
        if row["state"] == 1:
            stats["kept"] += int(status == "same")
            stats["recheck"] += int(status == "changed")
        if status != "same" and len(stats["examples"]) < 6:
            stats["examples"].append(dict(path=str(relative), status=status))
        pack = pack_name(str(new), relative.parent.parts, root["depth"])
        entry = (row["id"], row["path"], str(dest), pack, size, stamp, status == "missing", status == "changed")
        digest.update(repr((tuple(row), entry)).encode())
        batch.append(entry)
        if len(batch) == 500 or i == total:
            db.executemany("INSERT INTO relink VALUES(?,?,?,?,?,?,?,?)", batch)
            batch.clear()
        if time.monotonic() - last > .18 or i == total:
            progress(i, total)
            last = time.monotonic()
    if not new.is_dir():
        raise ValueError("目标盘已离线，请重新连接")
    stats["token"] = digest.hexdigest()
    stats["canApply"] = not total or stats["same"] + stats["timeOnly"] > 0
    return stats


def relocate(db, params, progress=lambda *_: None, cancelled=lambda: False):
    version = db.execute("PRAGMA data_version").fetchone()[0]
    with db:
        result = match(db, params, progress, cancelled)
        if not params.get("token"):
            return result
        if not result["canApply"] or params["token"] != result["token"]:
            raise ValueError("核对结果发生变化或选错目录，请重新预览")
    if cancelled():
        raise InterruptedError("操作已取消")
    old, new = Path(result["old"]), Path(result["new"])
    state = params["state"]
    progress(0, 0)
    # Hold the write reservation while a separate WAL reader takes the pre-change snapshot.
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("PRAGMA data_version").fetchone()[0] != version:
            raise ValueError("其他进程修改了索引，请重新预览")
        reader = sqlite3.connect((DATA/"catalog.db").as_uri()+"?mode=ro", uri=True)
        try:
            result["backup"] = backup(reader, state, "before-move")
        finally:
            reader.close()
        if cancelled() or not new.is_dir():
            raise ValueError("操作已取消或目标盘已离线，原索引未更改")
        # A transient unique namespace also allows moving a library up/down one level.
        if old.is_relative_to(new) or new.is_relative_to(old):
            db.execute("UPDATE files SET path=?||id WHERE root=?", ("relink:"+uuid.uuid4().hex+":", str(old)))
        if result["verified"]:
            db.execute("""UPDATE library_keys SET stamp=r.stamp FROM relink AS r JOIN files AS f ON f.id=r.fid
                WHERE library_keys.fid=r.fid AND library_keys.stamp=f.stamp AND r.changed=0 AND r.stamp!=f.stamp""")
            db.execute("""UPDATE model_vectors SET stamp=r.stamp FROM relink AS r JOIN files AS f ON f.id=r.fid
                WHERE model_vectors.fid=r.fid AND model_vectors.stamp=f.stamp AND r.changed=0 AND r.stamp!=f.stamp""")
            for table in ('quality_reports','preferences','music_reports','project_refs'):
                db.execute(f"""UPDATE {table} SET stamp=r.stamp FROM relink AS r JOIN files AS f ON f.id=r.fid
                    WHERE {table}.fid=r.fid AND {table}.stamp=f.stamp AND r.changed=0 AND r.stamp!=f.stamp""")
        changed = db.execute("""UPDATE files AS f SET path=r.dst,root=?,pack=r.pack,size=r.size,
            stamp=r.stamp,missing=r.missing FROM relink AS r WHERE f.id=r.fid""", (str(new),))
        if changed.rowcount != result["total"]:
            raise ValueError("索引在迁移期间发生变化，请重试")
        db.execute("""UPDATE analysis_log SET path=r.dst FROM relink AS r
                      WHERE analysis_log.path=r.src COLLATE NOCASE AND
                      (analysis_log.fid=r.fid OR analysis_log.fid IS NULL)""")
        db.execute("""UPDATE files SET state=0,guess='',candidate='',alt='',margin=NULL,seconds=NULL,
            rate=NULL,channels=NULL,encoding=NULL,peak=NULL,warning=NULL,error=NULL,analysis_model='clap'
            WHERE id IN (SELECT fid FROM relink WHERE changed=1)""")
        db.execute("""UPDATE project_deps SET fid=NULL,via='changed',digest=NULL
                      WHERE fid IN (SELECT fid FROM relink WHERE changed=1)""")
        for table, key in (("vectors", "id"), ("model_vectors", "fid"), ("library_keys","fid"),
                           ("quality_reports","fid"),("preferences","fid"),("music_reports","fid"),("project_refs","fid")):
            db.execute(f"DELETE FROM {table} WHERE {key} IN (SELECT fid FROM relink WHERE changed=1)")
        db.execute("UPDATE roots SET path=? WHERE path=?", (str(new), str(old)))
        transfer(db, remap(state, old, new))
        if cancelled() or not new.is_dir():
            raise ValueError("操作已取消或目标盘已离线，原索引未更改")
    return result
