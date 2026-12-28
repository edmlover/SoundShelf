"""Offline, non-destructive catalog. One short SQLite write transaction per batch."""
import os
import re
import sys
import time
import sqlite3
from pathlib import Path

HOME = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
DATA = Path(os.environ.get("SOUNDSHELF_DATA", Path(os.environ["LOCALAPPDATA"]) / "SoundShelf"))
FORMATS = set(".wav .wave .aif .aiff .aifc .flac .ogg .mp3 .caf .w64 .opus .rf64".split())
FX, MUSIC = "游戏音效", "音乐采样"
MATERIALS = {
    "木头":"wood wooden woodwork woodblock plywood timber lumber planks hardwood woodplank",
    "玻璃":"glass glasses glassware fiberglass windshield",
    "石头":"rock rocks stone stones gravel boulder boulders concrete brick bricks rubble pebble pebbles cobblestone",
    "金属":"metal metals metallic steel iron brass aluminum aluminium copper tin",
    "塑料":"plastic plastics", "陶瓷":"ceramic porcelain pottery ceramics",
    "布料":"cloth fabric textile clothing clothes", "纸张":"paper cardboard pages",
    "泥土":"dirt soil mud sand earth", "冰":"ice frozen", "橡胶":"rubber",
}
SFX = {
    "脚步":"footstep footsteps step steps walking running walk run foleyfoot",
    "门窗":"door doors gates gate window windows hatch",
    "武器":"gun gunshot pistol rifle bullet bullets sword knife weapon weapons shotgun",
    "爆炸":"explosion explosions explosive blast detonation detonate",
    "破碎":"break smash breaking broken shatter shattering debris destruction crack crush crash demolition crumble",
    "撞击":"impact impacts punch hit hits knock thud slam collision drop landing tap",
    "摩擦":"scrape scraping slide creak creaking friction scratch",
    "呼啸":"whoosh whooshes swoosh swish passby flyby transition transitions",
    "魔法":"magic magical magicspell spell spells sorcery cast",
    "机械":"mechanism machine machines machinery mechanical gears motor switches lever",
    "交通":"car truck airplane traffic vehicle transport engine",
    "界面":"ui interface notification beep menu button click",
    "科幻":"scifi laser robot robotic futuristic",
    "水流":"water liquid splash stream river bubbles underwater ocean waves",
    "火焰":"fire flame flames burning burn", "风雨":"wind rain storm thunder thunderstorm",
    "环境":"ambience ambient ambiance atmosphere roomtone city forest crowd",
    "动物":"animal animals dog cat bird birds insect insects",
    "人声":"voice human breath breathing shout scream vocal vocals",
    "铃铛":"bell bells chime chimes windchimes",
    "低频":"braam braams sub rumble bass", "转场":"riser stinger risers sweep sweeps",
}
SAM = {
    "底鼓":"kick kicks bd kickdrum 808kick", "军鼓":"snare snares snr sd rimshot",
    "踩镲":"hat hats hihat hihats hh chh ohh closedhat openhat hatloop",
    "镲片":"cymbal cymbals crash ride splash", "拍手":"clap claps snap snaps",
    "打击乐":"perc percs percussion tom toms shaker tambourine conga",
    "鼓组":"drum drums drumloop breakbeat beat drumfill", "贝斯":"bass basses 808 sub reese bassline",
    "吉他":"guitar gtr ukulele", "键盘":"keys piano rhodes organ keyboard",
    "弦乐":"strings string cello violin viola", "管乐":"trumpet brass flute horns horn sax",
    "合成器":"synth synths arp arps pluck lead leads synthwave",
    "铺底":"pad pads drone drones texture textures atmosphere ambience ambient",
    "人声":"vocal vocals vox choir singing vocalchop voice",
    "特效":"fx sfx riser sweep downlifter impact noise effects glitches glitch",
    "旋律":"melody melodic chord chords music", "循环":"loop loops",
}
PREFIXES = {
    "foot":"脚步","door":"门窗","glas":"玻璃","wood":"木头","rock":"石头","metl":"金属",
    "mech":"机械","mach":"机械","watr":"水流","fire":"火焰","expl":"爆炸","mag":"魔法",
    "amb":"环境","anim":"动物","bird":"动物","weap":"武器","gun":"武器","swsh":"呼啸",
    "veh":"交通","wind":"风雨","scifi":"科幻","dsgnimpt":"撞击","dsgnstngr":"转场","ui":"界面",
}
def lookup(bank):
    return {word:k for k,v in bank.items() for word in v.split()}
MT, ST, AT = map(lookup, (MATERIALS, SFX, SAM))
def match(text, words, labels):
    for t in re.findall("[a-z0-9]+", text.lower()):
        if t in words:
            return words[t]
    return next((k for k in labels if k in text), "")

def identify(name, folder, kind):
    stem = Path(name).stem
    m = re.match(r"([A-Z]{2,}[A-Za-z0-9]*)(?:[-_])", stem)
    pref = next((v for k,v in PREFIXES.items() if m and m[1].lower().startswith(k)), "")
    mat = cat = ""
    if kind == FX:
        mat = pref if pref in MATERIALS else match(stem, MT, MATERIALS)
        cat = pref if pref not in MATERIALS else ""
        if not cat:
            cat = match(re.sub("([a-z])([A-Z])", r"\1 \2", stem), ST, SFX)
        if pref in MATERIALS and not cat:
            cat = next((v for k,v in {"crsh":"破碎","brk":"破碎","impt":"撞击","hit":"撞击","scrp":"摩擦","creak":"摩擦"}.items() if k in m[1].lower()), "")
    else:
        cat = match(stem, AT, SAM)
    for part in reversed(folder):
        if not cat:
            cat = match(part, ST if kind == FX else AT, SFX if kind == FX else SAM)
        if kind == FX and not mat and len(part.split()) <= 3 and not part.lower().startswith("rock the "):
            mt = {MT[t] for t in re.findall("[a-z0-9]+",part.lower()) if t in MT}
            if len(mt) == 1: mat = mt.pop()
    return cat,mat

def ensure_personal(db):
    # Also used after restoring an older catalog. No media scan or rewrite.
    db.executescript("""
    CREATE TABLE IF NOT EXISTS preferences(
        fid INTEGER PRIMARY KEY, vote INTEGER NOT NULL DEFAULT 0 CHECK(vote IN (-1,0,1)),
        plays INTEGER NOT NULL DEFAULT 0, baskets INTEGER NOT NULL DEFAULT 0,
        drags INTEGER NOT NULL DEFAULT 0, size INTEGER, stamp INTEGER
    );
    CREATE TABLE IF NOT EXISTS learning_options(
        id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS project_deps(
        project TEXT NOT NULL, source TEXT NOT NULL, name TEXT NOT NULL, items INTEGER NOT NULL,
        fid INTEGER, via TEXT NOT NULL, digest TEXT,
        PRIMARY KEY(project,source)
    );
    CREATE INDEX IF NOT EXISTS dep_by_fid ON project_deps(fid);
    CREATE TABLE IF NOT EXISTS projects(
        code TEXT PRIMARY KEY,name TEXT NOT NULL,updated INTEGER NOT NULL,missed INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS project_options(id INTEGER PRIMARY KEY,enabled INTEGER,learn INTEGER);
    CREATE TABLE IF NOT EXISTS project_refs(
        project TEXT NOT NULL,fid INTEGER NOT NULL,size INTEGER,stamp INTEGER,items INTEGER NOT NULL,
        PRIMARY KEY(project,fid)
    );
    CREATE INDEX IF NOT EXISTS project_fid ON project_refs(fid);
    CREATE TABLE IF NOT EXISTS music_reports(
        fid INTEGER PRIMARY KEY, size INTEGER NOT NULL, stamp INTEGER NOT NULL,
        checked INTEGER, report TEXT, overrides TEXT NOT NULL DEFAULT '{}',
        bpm REAL, tonal TEXT, form TEXT
    );
    CREATE INDEX IF NOT EXISTS ix_music_bpm ON music_reports(bpm);
    CREATE INDEX IF NOT EXISTS ix_music_form ON music_reports(form,tonal);
    CREATE TABLE IF NOT EXISTS quality_reports(
        fid INTEGER PRIMARY KEY, size INTEGER NOT NULL, stamp INTEGER NOT NULL,
        grade TEXT, score INTEGER, checked INTEGER, report TEXT NOT NULL
    );
    """)

def connect():
    DATA.mkdir(parents=True,exist_ok=True)
    db = sqlite3.connect(DATA / "catalog.db", timeout=30)
    db.row_factory = sqlite3.Row
    db.executescript("""
    PRAGMA journal_mode=WAL;
    PRAGMA synchronous=NORMAL;
    CREATE TABLE IF NOT EXISTS roots(path TEXT PRIMARY KEY COLLATE NOCASE,kind TEXT,depth INT);
    CREATE TABLE IF NOT EXISTS files(
        id INTEGER PRIMARY KEY, path TEXT UNIQUE COLLATE NOCASE, root TEXT COLLATE NOCASE,
        name TEXT, pack TEXT, kind TEXT, size INT, stamp INT, cat TEXT, mat TEXT,
        guess TEXT DEFAULT '', candidate TEXT DEFAULT '', alt TEXT DEFAULT '', margin REAL,
        rating INT DEFAULT 0, custom TEXT DEFAULT '', fixed TEXT DEFAULT '', tags TEXT DEFAULT '',
        seconds REAL, rate INT, channels INT, encoding TEXT, peak REAL, warning TEXT,
        state INT DEFAULT 0, error TEXT, seen INT, missing INT DEFAULT 0,
        category TEXT GENERATED ALWAYS AS (coalesce(nullif(custom,''),nullif(cat,''),nullif(guess,''),'未分类')) VIRTUAL,
        material TEXT GENERATED ALWAYS AS (coalesce(nullif(fixed,''),nullif(mat,''),nullif(candidate,''),'未定')) VIRTUAL
    );
    CREATE TABLE IF NOT EXISTS vectors(id INTEGER PRIMARY KEY, v BLOB);
    CREATE TABLE IF NOT EXISTS library_keys(
        fid INTEGER PRIMARY KEY, size INTEGER NOT NULL, stamp INTEGER NOT NULL, digest BLOB NOT NULL
    );
    CREATE TABLE IF NOT EXISTS model_vectors(
        fid INTEGER NOT NULL, model TEXT NOT NULL, stamp INTEGER NOT NULL, v BLOB NOT NULL,
        PRIMARY KEY(fid,model)
    );
    CREATE INDEX IF NOT EXISTS ix_model_vectors ON model_vectors(model);
    CREATE INDEX IF NOT EXISTS ix_root ON files(root);
    CREATE INDEX IF NOT EXISTS ix_pack ON files(pack);
    CREATE INDEX IF NOT EXISTS ix_state ON files(state);
    CREATE INDEX IF NOT EXISTS ix_rating ON files(rating);
    CREATE INDEX IF NOT EXISTS ix_audition ON files(state DESC,(mat IN ('玻璃','木头','石头')) DESC,name COLLATE NOCASE);
    CREATE INDEX IF NOT EXISTS ix_name ON files(name COLLATE NOCASE);
    """)
    if not any(row[1]=="analysis_model" for row in db.execute("PRAGMA table_info(files)")):
        try:
            db.execute("ALTER TABLE files ADD COLUMN analysis_model TEXT NOT NULL DEFAULT 'clap'")
        except sqlite3.OperationalError as exc:
            if "duplicate column name" not in str(exc): raise
    ensure_personal(db)
    return db

def register(db, root, kind, depth):
    root = str(Path(root).resolve())
    with db:
        for (prev,) in db.execute("SELECT path FROM roots"):
            if os.path.normcase(root)==os.path.normcase(prev): continue
            try: shared = os.path.commonpath([prev,root])
            except ValueError: continue
            if os.path.normcase(shared) in (os.path.normcase(prev),os.path.normcase(root)):
                raise ValueError("此目录与已有素材库重叠  " + prev)
        db.execute("INSERT OR REPLACE INTO roots VALUES(?,?,?)",(root,kind,depth))
    return root

def pack_name(root, parts, depth):
    if depth < 0:
        depth = 2
        if len(parts) >= 3 and parts[1] in ("SM","CT","RTS","PG","KS","OS-19Bundle","VR","Samples","261105","_Scattered"):
            depth = 3
        if len(parts) >= 4 and parts[1:3]==("261105","Sample"):
            depth = 4
    return parts[min(len(parts),depth)-1] if parts and depth else Path(root).name or root

def scan(db, root, kind, depth, cancelled=lambda:False, report=print):
    if not os.path.isdir(root):
        raise FileNotFoundError("素材盘未连接  "+root)
    marker = time.time_ns()
    total = failed = 0
    todo = [root]
    batch = []
    def flush():
        with db:
            db.executemany("""
              INSERT INTO files(path,root,name,pack,kind,size,stamp,cat,mat,seen)
              VALUES(?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(path) DO UPDATE SET
              seen=excluded.seen, missing=0, pack=excluded.pack, kind=excluded.kind,
              cat=excluded.cat, mat=excluded.mat, size=excluded.size,stamp=excluded.stamp,
              state=CASE WHEN stamp!=excluded.stamp OR size!=excluded.size OR kind!=excluded.kind OR state=-1 THEN 0 ELSE state END
            """,batch)
        batch.clear()
        report(f"索引  {Path(root).name}    {total:,} 条")
    while todo:
        if cancelled(): return
        directory = todo.pop()
        parts = Path(directory).relative_to(root).parts
        pack = pack_name(root,parts,depth)
        try:
            with os.scandir(directory) as entries:
                for ent in entries:
                    if ent.is_dir(follow_symlinks=False):
                        if not ent.stat(follow_symlinks=False).st_file_attributes & 1024:
                            todo.append(ent.path)
                    elif os.path.splitext(ent.name)[1].lower() in FORMATS and ent.is_file(follow_symlinks=False):
                        st = ent.stat()
                        cat,mat = identify(ent.name,parts,kind)
                        total += 1
                        batch.append((ent.path,root,ent.name,pack,kind,st.st_size,st.st_mtime_ns,cat,mat,marker))
                        if len(batch)>=500:
                            flush()
                            if cancelled(): return
        except OSError as e:
            failed += 1
            with (DATA/"scan.log").open("a",encoding="utf8") as log: print(e,file=log)
    flush()
    with db:
        if not failed and os.path.isdir(root):
            db.execute("UPDATE files SET missing=1 WHERE root=? AND seen!=?",(root,marker))
        db.execute("""UPDATE files SET guess='',candidate='',alt='',margin=NULL,seconds=NULL,rate=NULL,
            channels=NULL,encoding=NULL,peak=NULL,warning=NULL,error=NULL WHERE state=0 AND root=? AND seconds IS NOT NULL""",(root,))
        db.execute("DELETE FROM vectors WHERE id IN (SELECT id FROM files WHERE state=0 AND root=?)",(root,))
        db.execute("DELETE FROM model_vectors WHERE fid IN (SELECT id FROM files WHERE state=0 AND root=?)",(root,))
        db.execute("""UPDATE project_deps SET fid=NULL,via='changed',digest=NULL WHERE fid IN
            (SELECT f.id FROM files f JOIN project_refs p ON p.fid=f.id
             WHERE f.root=? AND (f.stamp!=p.stamp OR f.size!=p.size))""",(root,))
        for table in ('quality_reports','preferences','music_reports','project_refs'):
            db.execute(f"""DELETE FROM {table} WHERE fid IN (
                SELECT id FROM files f JOIN {table} t ON f.id=t.fid
                WHERE f.root=? AND (t.stamp!=f.stamp OR t.size!=f.size))""",(root,))
        db.execute("""DELETE FROM library_keys WHERE fid IN
            (SELECT id FROM files JOIN library_keys ON id=fid WHERE root=? AND
            (files.size!=library_keys.size OR files.stamp!=library_keys.stamp))""",(root,))
    if failed: report(f"{failed} 个目录读取出错，详见 scan.log")
    return total

