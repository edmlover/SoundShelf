"""Opt-in local REAPER snapshots. Never open a pathname supplied by the bridge."""
import hashlib
import os
from pathlib import Path
import re
import time
from catalog import DATA, FORMATS

INBOX = DATA / "ReaperInbox"
MAX_SIZE = 16 * 1024**2


def options(db):
    row = db.execute("SELECT enabled,learn FROM project_options WHERE id=1").fetchone()
    return dict(enabled=bool(row and row[0]), learn=bool(row and row[1]))


def identity(path):
    return hashlib.sha256(os.path.normcase(os.path.normpath(str(path))).encode()).hexdigest()


def dependencies(db, code):
    return [dict(row) for row in db.execute("""SELECT d.*,f.path original,f.missing FROM project_deps d
        LEFT JOIN files f ON d.fid=f.id WHERE project=? ORDER BY d.name,d.source""",(code,))]


def replace(db, code, name, deps):
    # Called inside one transaction. One project contributes at most one vote per fid.
    missed=sum(d["items"] for d in deps if d["fid"] is None)
    db.execute("INSERT OR REPLACE INTO projects VALUES(?,?,?,?)",(code,name,int(time.time()),missed))
    db.execute("DELETE FROM project_refs WHERE project=?", (code,))
    db.execute("DELETE FROM project_deps WHERE project=?", (code,))
    db.executemany("""INSERT INTO project_deps(project,source,name,items,fid,via,digest)
        VALUES(:project,:source,:name,:items,:fid,:via,:digest)""",
        (dict(d,project=code) for d in deps))
    db.execute("""INSERT INTO project_refs SELECT d.project,f.id,f.size,f.stamp,sum(d.items)
        FROM project_deps d JOIN files f ON f.id=d.fid WHERE d.project=? GROUP BY f.id""",(code,))


def ingest(db, text):
    lines = text.splitlines()
    if not lines or not lines[0].startswith("SS1\t"):
        raise ValueError("无法识别工程快照")
    project = Path(lines[0][4:])
    if not project.is_absolute() or project.suffix.lower() != ".rpp":
        raise ValueError("请先保存为 RPP 工程")
    code = identity(project)
    prior = {d["source"]:d for d in dependencies(db,code)}
    records = {}
    for line in lines[1:]:
        n, sep, path = line.partition("\t")
        if not sep or not n.isdecimal() or not 1 <= int(n) <= 10000000 or not path:
            raise ValueError("工程引用数据不完整")
        path = os.path.normpath(os.path.join(project.parent, path))
        source = identity(path)
        if source in records:
            records[source]["items"]+=int(n)
            continue
        supported=Path(path).suffix.lower() in FORMATS
        row = db.execute("SELECT id FROM files WHERE path=? AND missing=0",(path,)).fetchone() if supported else None
        record=dict(source=source,name=Path(path).name,items=int(n),fid=row[0] if row else None,
                    via="path" if row else "unknown" if supported else "unsupported",digest=None)
        old=prior.get(source)
        if not row and old and old["fid"] and old["via"]=="confirmed":
            record.update(fid=old["fid"],via="confirmed",digest=old["digest"])
        records[source]=record
    with db:
        replace(db,code,project.stem,list(records.values()))
    return code


def inbox_files():
    return sorted((p for p in INBOX.glob("*.shelf") if re.fullmatch("[a-fA-F0-9]{32}\\.shelf",p.name)
                   and not p.is_symlink() and p.is_file()), key=lambda p:p.stat().st_mtime_ns)


def disable():
    (INBOX / "enabled").unlink(missing_ok=True)
    for f in inbox_files():
        f.unlink(missing_ok=True)


def sync(db):
    if not options(db)["enabled"]:
        return False
    INBOX.mkdir(exist_ok=True,parents=True)
    part = INBOX / "enabled.tmp"
    part.write_text(str(int(time.time())), encoding="ascii")
    part.replace(INBOX/"enabled")
    changed = False
    for f in inbox_files():
        if f.stat().st_size > MAX_SIZE:
            raise ValueError("工程快照超过 16 MB，请停用同步并检查工程")
        ingest(db, f.read_text(encoding="utf-8-sig"))
        f.unlink()
        changed = True
    return changed


def state(db):
    rows = list(map(dict,db.execute("""SELECT p.code,p.name,p.updated,coalesce((SELECT sum(CASE WHEN d.fid IS NULL THEN d.items ELSE 0 END)
        FROM project_deps d WHERE d.project=p.code),p.missed) missed,
        count(r.fid) sounds, coalesce(sum(r.items),0) items
        FROM projects p LEFT JOIN project_refs r ON p.code=r.project
        GROUP BY p.code ORDER BY p.updated DESC,p.name""")))
    return dict(**options(db), projects=rows)


def configure(db,p):
    if p.get("action")=="clear":
        disable()
        with db:
            db.execute("DELETE FROM project_options")
            db.execute("DELETE FROM project_refs")
            db.execute("DELETE FROM project_deps")
            db.execute("DELETE FROM projects")
    elif p.get("action")=="remove":
        with db:
            db.execute("DELETE FROM project_refs WHERE project=?",(p["code"],))
            db.execute("DELETE FROM project_deps WHERE project=?",(p["code"],))
            db.execute("DELETE FROM projects WHERE code=?",(p["code"],))
    else:
        old=options(db)
        enabled=p.get("enabled",old["enabled"]) is True
        learn=p.get("learn",old["learn"]) is True
        if not enabled or not old["enabled"]:
            disable()
        with db:
            db.execute("INSERT OR REPLACE INTO project_options VALUES(1,?,?)",(enabled,learn))
        sync(db)
    return state(db)
