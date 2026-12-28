"""Bounded, read-only audio analysis. Effective fields are materialized for SQL filters."""
import json
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr
from key29 import analyze_key
from rhythm29 import analyze_rhythm

PITCHES = "C C# D D# E F F# G G# A A# B".split()
KEYS = {pitch + mode for pitch in PITCHES for mode in ("", " major", " minor")}
FIELDS = ("bpm", "key", "form")
RATE = 22050
LIMIT = 60


def validate(data):
    if not isinstance(data, dict) or set(data).difference(FIELDS):
        raise ValueError("无效的校准字段")
    bpm = data.get("bpm")
    if bpm is not None and (type(bpm) not in (int, float) or not 20 <= bpm <= 400):
        raise ValueError("BPM 需要在 20 到 400 之间")
    key = data.get("key")
    if key is not None and (not isinstance(key, str) or key not in KEYS):
        raise ValueError("请选择根音或大小调")
    if data.get("form") not in (None, "loop", "oneshot"):
        raise ValueError("无效的素材类型")


def check(row):
    stat = Path(row["path"]).stat()
    if (row["size"], row["stamp"]) != (stat.st_size, stat.st_mtime_ns):
        raise ValueError("原件已变化，请刷新索引后重试")


def read(db, row):
    record = db.execute("SELECT * FROM music_reports WHERE fid=? AND size=? AND stamp=?",
                        (row["id"], row["size"], row["stamp"])).fetchone()
    return dict(record) if record else {}


def info(db, row):
    check(row)
    record = read(db, row)
    auto = json.loads(record.get("report") or "{}")
    manual = json.loads(record.get("overrides", "{}"))
    values = {k: auto.get(k) for k in FIELDS}
    result = dict(path=row["path"], analyzed=bool(auto), checked=record.get("checked"),
                  overrides=manual, auto=values, bpm_confidence=0, key_confidence=0,
                  form_confidence=0, rhythm_note="", key_note="")
    return {**result, **values, **auto, **manual}


def fields(db, row):
    r = read(db, row)
    return dict(musicSeconds=json.loads(r.get("report") or "{}").get("seconds"),
                bpm=r.get("bpm"), tonal=r.get("tonal"), form=r.get("form"),
                musicChecked=r.get("checked"), musicEdited=r.get("overrides", "{}") != "{}")


def save(db, row, manual=None, report=None):
    # Acquire the writer before merging. A manual correction can arrive mid-analysis.
    if manual is not None:
        validate(manual)
    elif report is None:
        raise ValueError("缺少校准内容")
    check(row)
    with db:
        db.execute("BEGIN IMMEDIATE")
        r = read(db, row)
        if manual is None:
            manual = json.loads(r.get("overrides", "{}"))
        checked = int(time.time()) if report is not None else r.get("checked")
        if report is None:
            report = json.loads(r.get("report") or "{}")
        effective = {**report, **manual}
        values = [effective.get(k) for k in FIELDS]
        body = json.dumps(report, ensure_ascii=False, allow_nan=False) if report else None
        cursor = db.execute("""INSERT OR REPLACE INTO music_reports
                (fid,size,stamp,checked,report,overrides,bpm,tonal,form)
                SELECT id,size,stamp,?,?,?,?,?,? FROM files
                WHERE id=? AND path=? AND size=? AND stamp=? AND missing=0""",
                (checked, body, json.dumps(manual), *values, row["id"], row["path"], row["size"], row["stamp"]))
        if cursor.rowcount != 1:
            raise ValueError("索引发生变化，请重新选择素材")
        if not report and not manual:
            db.execute("DELETE FROM music_reports WHERE fid=?", (row["id"],))
    return info(db, row)


def analyze(row, stop):
    check(row)
    with sf.SoundFile(row["path"]) as f:
        if not f.frames or f.samplerate <= 0:
            raise ValueError("音频为空")
        # Limit temporary RAM even on high-rate multichannel recordings.
        limit = min(f.frames, LIMIT * f.samplerate)
        blocks = []
        for block in f.blocks(blocksize=32768, frames=limit, dtype="float32", always_2d=True):
            if stop():
                raise InterruptedError
            if not np.isfinite(block).all():
                raise ValueError("音频含有无效采样值")
            mono = block.mean(axis=1)
            if np.abs(mono).max() < .01 * np.abs(block).max():
                mono = block[:, np.argmax(np.sum(block * block, axis=0))].copy()
            blocks.append(mono)
        x = soxr.resample(np.concatenate(blocks), f.samplerate, RATE)
        partial = limit < f.frames
        seconds = f.frames / f.samplerate
    if stop():
        raise InterruptedError
    rhythm = analyze_rhythm(x, RATE)
    if stop():
        raise InterruptedError
    tonal = analyze_key(x, RATE)
    if partial:
        rhythm.update(form=None, form_confidence=0,
                      rhythm_note="仅检查前 60 秒，未判断整段循环类型。")
        tonal["key_note"] = "前 60 秒 · " + tonal["key_note"]
    return {**rhythm, **tonal, "partial": partial, "seconds": seconds}


def add_filters(raw, cond, args):
    if not raw:
        return
    data = json.loads(raw) if isinstance(raw, str) else raw
    terms = []
    values = []
    state = data.get("state")
    if state == "todo":
        cond.append("id NOT IN (SELECT fid FROM music_reports WHERE checked IS NOT NULL)")
    elif state == "done":
        terms.append("checked IS NOT NULL")
    elif state == "manual":
        terms.append("overrides!='{}'")
    if data.get("form"):
        terms.append("form=?")
        values.append(data["form"])
    if data.get("key"):
        terms.append("tonal=?")
        values.append(data["key"])
    for name, op in (("min", ">="), ("max", "<=")):
        if data.get(name):
            terms.append("bpm" + op + "?")
            values.append(float(data[name]))
    if terms:
        cond.append("id IN (SELECT fid FROM music_reports WHERE " + " AND ".join(terms) + ")")
        args.extend(values)


def pending(db, filters, scope, count=False):
    if scope.get("ref") or scope.get("order") == "taste":
        raise ValueError("相似列表请直接多选分析")
    cond, args = filters(scope)
    cond += " AND id NOT IN (SELECT fid FROM music_reports WHERE checked IS NOT NULL)"
    for (root,) in db.execute("SELECT path FROM roots"):
        if not Path(root).is_dir():
            cond += " AND root!=?"
            args.append(root)
    if count:
        return db.execute("SELECT count(*) FROM files WHERE " + cond, args).fetchone()[0]
    return [r[0] for r in db.execute("SELECT id FROM files WHERE " + cond, args)]


def label(data):
    parts = [f"{data['bpm']:g} BPM" if data.get("bpm") else "", data.get("key"),
             {"loop": "Loop", "oneshot": "One Shot"}.get(data.get("form"))]
    return " · ".join(filter(None, parts)) or "证据不足，待校准"
