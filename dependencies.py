"""3.1: manual folder permission, byte identity, reviewed mapping, portable media archive."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import time
import uuid

import soundfile as sf

from catalog import FORMATS
from library import file_digest
import project_usage as usage

_plan = None


def invalidate():
    global _plan
    _plan = None


def guard(stop):
    if stop():
        raise InterruptedError("已取消，未更改工程引用")


def walk_audio(root,stop):
    pending=[root]
    while pending:
        guard(stop)
        with os.scandir(pending.pop()) as entries:
            for ent in entries:
                guard(stop)
                meta=ent.stat(follow_symlinks=False)
                if ent.is_symlink() or getattr(meta,'st_file_attributes',0)&stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    continue
                if ent.is_dir(follow_symlinks=False):
                    pending.append(Path(ent.path))
                elif ent.is_file(follow_symlinks=False) and Path(ent.name).suffix.lower() in FORMATS:
                    yield Path(ent.path)


def stamp(path):
    s=path.stat()
    return (s.st_size,s.st_mtime_ns)


def checked(path,root):
    f=Path(path)
    if not f.resolve(strict=True).is_relative_to(Path(root).resolve(strict=True)) or not f.is_file():
        raise ValueError("文件不在所选目录内")
    return f


def signature(db,code):
    info=db.execute("SELECT name,updated FROM projects WHERE code=?",(code,)).fetchone()
    if not info:return None
    return (tuple(info),usage.dependencies(db,code))


def inspect(db,code):
    before=signature(db,code)
    if not before:raise ValueError("该工程已移除")
    (name,_),deps=before
    if not deps:
        # 3.0 stored a count for misses, without their names or path identities.
        deps=[dict(name=Path(r['path']).name,original=r['path'],items=r['items'],
                   missing=r['missing'],via="path",fid=r["fid"]) for r in db.execute(
            "SELECT f.path,f.missing,r.items,r.fid FROM project_refs r JOIN files f ON f.id=r.fid WHERE r.project=?",(code,))]
    return dict(name=name,code=code,rows=deps,legacy=not before[1],fl=code.startswith("fl-"))


def preview(db,p,progress,stop):
    global _plan
    invalidate()
    root=Path(p["directory"]).resolve(strict=True)
    fl=not p.get("code")
    if not root.is_dir() or root.parent==root:
        raise ValueError("请选择单个工程或 FL 导出目录")
    code="fl-"+usage.identity(root) if fl else p["code"]
    before=signature(db,code)
    if not fl and (not before or not before[1] or code.startswith("fl-")):
        raise ValueError("需要重新运行 REAPER 动作获取新版快照")
    name=root.name if fl else before[0][0]
    deps={} if fl else {r["source"]:dict(r) for r in before[1]}
    wanted={key for key,d in deps.items() if d["via"] not in ("path","unsupported")}
    media={}
    for file in walk_audio(root,stop):
        key=usage.identity(file)
        if not fl and key not in wanted:continue
        if fl:deps[key]=dict(source=key,name=file.name,items=1,via="unknown",fid=None,digest=None)
        media[key]=file
    if not media:raise ValueError("此目录没有待核对的声音，请检查所选路径和最新工程快照")
    # Filter the indexed candidates once by size, without enumerating other folders.
    sizes={key:stamp(f) for key,f in media.items()}
    db.execute("CREATE TEMP TABLE IF NOT EXISTS required_size(n INTEGER PRIMARY KEY)")
    with db:
        db.execute("DELETE FROM required_size")
        db.executemany("INSERT OR IGNORE INTO required_size VALUES(?)",((s,) for s,_ in sizes.values()))
    sql="""SELECT f.id,f.path,f.root,f.size,f.stamp,k.digest
        FROM files f LEFT JOIN library_keys k ON k.fid=f.id AND k.stamp=f.stamp AND k.size=f.size
        WHERE f.missing=0 AND f.size IN (SELECT n FROM required_size)"""
    results=[]
    skipped=0
    hashes={}
    todo=len(media)
    progress(0,todo)
    for i,(key,path) in enumerate(media.items()):
        guard(stop)
        size,mtime=sizes[key]
        checked(path,root)
        if size:
            digest=file_digest(path,size,mtime,stop)
            hashes.setdefault((size,digest),[]).append(key)
        else:digest=None
        d=deps[key]
        results.append(dict(source=key,name=str(path.relative_to(root)),items=d["items"],
                            candidates=[],previous=d["fid"],digest=digest.hex() if digest else None))
        progress(i+1,todo)
    answers={r["source"]:r for r in results}
    rows=db.execute(sql).fetchall()
    for i,row in enumerate(rows):
        guard(stop)
        try:
            original=checked(row["path"],row["root"])
            if stamp(original)!=(row["size"],row["stamp"]):raise ValueError("原件变化")
            digest=row["digest"] or file_digest(original,row["size"],row["stamp"],stop)
        except InterruptedError:raise
        except (OSError,ValueError):
            skipped+=1
            continue
        for key in hashes.get((row["size"],digest),[]):
            answers[key]["candidates"].append(dict(id=row["id"],path=row["path"]))
        if i%25==0 or i==len(rows)-1:progress(todo+i+1,todo+len(rows))
    guard(stop)
    results.sort(key=lambda d:d["name"].casefold())
    token=uuid.uuid4().hex
    _plan=dict(token=token,root=root,code=code,name=name,fl=fl,original=before,
               deps=deps,media=media,answers=answers,sizes=sizes)
    return dict(name=name,token=token,rows=results,fl=fl,skipped=skipped,
                omitted=len(wanted-set(media)),replace=bool(before and fl))


def apply(db,p,progress,stop):
    plan=_plan
    if not plan or p.get("token")!=plan["token"] or plan["original"]!=signature(db,plan["code"]):
        raise ValueError("工程记录已变化，请重新核对")
    decisions=p["choices"]
    if not isinstance(decisions,dict) or set(decisions)-set(plan["media"]):
        raise ValueError("未识别的候选")
    deps={k:dict(v) for k,v in plan["deps"].items()}
    original_hash={}
    for i,(key,path) in enumerate(plan["media"].items()):
        guard(stop)
        choice=decisions.get(key)
        answer=plan["answers"][key]
        d=deps[key]
        d.update(fid=None,digest=None,via="unknown")
        if choice is not None:
            if choice not in [x["id"] for x in answer["candidates"]]:
                raise ValueError("请选择核对过的原件")
            row=db.execute("SELECT * FROM files WHERE id=? AND missing=0",(choice,)).fetchone()
            if not row:raise ValueError("原件已失效，请重新核对")
            size,mtime=plan["sizes"][key]
            current=file_digest(checked(path,plan["root"]),size,mtime,stop)
            if choice not in original_hash:
                original_hash[choice]=file_digest(checked(row["path"],row["root"]),row["size"],row["stamp"],stop)
            if current.hex()!=answer["digest"] or original_hash[choice]!=current:
                raise ValueError("文件已更改，请重新核对")
            d.update(fid=choice,digest=current.hex(),via="confirmed")
        progress(i+1,len(plan["media"]))
    guard(stop)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if plan["original"]!=signature(db,plan["code"]):raise ValueError("快照过期")
        usage.replace(db,plan["code"],plan["name"],list(deps.values()))
        guard(stop)
    invalidate()
    return inspect(db,plan["code"])


def archive(db,p,progress,stop):
    code=p["code"]
    out=Path(p["directory"]).resolve(strict=True)
    view=inspect(db,code)
    records=view["rows"]
    rows=db.execute("""SELECT f.*,r.items FROM project_refs r JOIN files f ON r.fid=f.id
                       WHERE r.project=? ORDER BY f.id""",(code,)).fetchall()
    if not rows:raise ValueError("没有可归档的已匹配素材")
    missed=db.execute("SELECT missed FROM projects WHERE code=?",(code,)).fetchone()[0] if view["legacy"] else sum(d["items"] for d in records if d["fid"] is None)
    files={}
    failures=[]
    target=out/("SoundShelf-"+time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:6])
    with tempfile.TemporaryDirectory(dir=out,prefix=".shelf-") as work:
        base=Path(work)
        (base/"Media").mkdir()
        for i,row in enumerate(rows):
            guard(stop)
            try:
                file=checked(row["path"],row["root"])
                if row["missing"] or stamp(file)!=(row["size"],row["stamp"]):
                    raise ValueError("索引过期")
            except (OSError,ValueError):
                failures.append(row["id"])
            else:
                rel="Media/"+str(row["id"])+"-"+file.stem[:72]+file.suffix
                digest=hashlib.sha256()
                with file.open("rb") as src,(base/rel).open("xb") as dst:
                    while chunk:=src.read(1024**2):
                        guard(stop)
                        digest.update(chunk)
                        dst.write(chunk)
                if stamp(file)!=(row["size"],row["stamp"]) or file_digest(base/rel,*stamp(base/rel),stop)!=digest.digest():
                    raise ValueError("归档文件核对失败，请确认原件未变化")
                try:
                    info=sf.info(base/rel)
                    seconds=round(info.frames/info.samplerate,6)
                except (RuntimeError,OSError,ValueError,ZeroDivisionError):
                    seconds=None
                files[row["id"]]=dict(file=rel,name=file.name,sha256=digest.hexdigest(),items=row["items"],seconds=seconds)
            progress(i+1,len(rows))
        if not files:raise ValueError("原件均离线或已更改，未生成归档")
        refs=[dict(name=d["name"],items=d["items"],via=d["via"],file=files.get(d.get("fid"),{}).get("file")) for d in records]
        manifest=dict(schema="soundshelf.media.v1",name=view["name"],source="fl-folder" if view["fl"] else "reaper",
                      unmatched=missed,unavailable=len(failures),media=list(files.values()),dependencies=refs)
        (base/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf8")
        guard(stop)
        base.rename(target)
    return dict(path=str(target),count=len(files),unavailable=len(failures),missed=missed)
