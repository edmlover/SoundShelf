"""Preflight estimates built from local benchmark medians and indexed metadata."""

import math
from pathlib import Path

import soundfile as sf


# Seconds for 1 s, 10 s and 30 s clips on the reference PC at four CPU threads.
SPEED = {
    "xxs": ((.011, .054, .231), (.011, .017, .028)),
    "xs": ((.014, .094, .403), (.010, .017, .027)),
    "small": ((.029, .195, .737), (.009, .017, .029)),
    "medium": ((.036, .239, .893), (.008, .015, .027)),
    "large": ((.118, .792, 2.161), (.008, .017, .041)),
}
PROFILES = {"first": 1, "spread": 3, "dense": 5, "continuous": 1}


def window_count(seconds, profile):
    return min(PROFILES[profile], max(1, math.ceil(seconds / 10))) if seconds > 10.05 else 1


def select_pending(db, filters, scope):
    clause, args = filters(scope or {})
    for (root,) in db.execute("SELECT path FROM roots"):
        if not Path(root).is_dir():
            clause += " AND root!=?"
            args.append(root)
    return db.execute("SELECT id,seconds,size FROM files WHERE state=0 AND " + clause, args)


def _selected_rows(db, ids, paths):
    seen = set()
    for key, values in (("id", ids), ("path", paths)):
        for offset in range(0, len(values), 500):
            batch = values[offset:offset+500]
            slots = ",".join("?" * len(batch))
            rows = db.execute(f"SELECT id,path,seconds,size FROM files WHERE missing=0 AND {key} IN ({slots})", batch)
            by_key = {row[key]: row for row in rows}
            for value in batch:
                row = by_key.get(value)
                identifier = row["id"] if row else (key, value)
                if identifier in seen:
                    continue
                seen.add(identifier)
                yield row["seconds"] if row else None, row["size"] if row else None, row["path"] if row else value if key == "path" else None


def _inference(model, device, seconds, profile, threads):
    windows = window_count(seconds, profile)
    if model == "clap":
        return windows * .076 * (4 / threads) ** .55, windows
    short, medium, long = SPEED[model][device == "cuda"]
    length = min(seconds, 30 if profile == "continuous" else 10)
    if length <= 1:
        cost = short
    elif length <= 10:
        cost = short + (length - 1) / 9 * (medium - short)
    else:
        cost = medium + (length - 10) / 20 * (long - medium)
    return windows * cost * ((4 / threads) ** .55 if device == "cpu" else 1), windows


def estimate(db, filters, params, warm=False, gpu=False, queue_size=0, inspect_headers=False):
    model = params["model"]
    device = "cuda" if model != "clap" and (params["device"] == "cuda" or params["device"] == "auto" and gpu) else "cpu"
    ids, paths = params.get("ids", ()), params.get("paths", ())
    selected = bool(ids or paths)
    if selected:
        rows = _selected_rows(db, ids, paths)
    else:
        rows = ((row["seconds"], row["size"], None) for row in select_pending(db, filters, params.get("scope")))
    low = high = 0.
    total = unknown = clips = 0
    headers = 0
    for seconds, size, path in rows:
        if not seconds and path and inspect_headers and headers < 24:
            headers += 1
            try:
                seconds = sf.info(path).duration
                if size is None:
                    size = Path(path).stat().st_size
            except (OSError, RuntimeError):
                pass
        if not seconds:
            unknown += 1
            # Estimate from a short effect at the low end and a typical long sample at the high end.
        min_seconds = max(.1, seconds or 2.)
        max_seconds = max(.1, seconds or 18.)
        fast, windows = _inference(model, device, min_seconds, params["profile"], params["threads"])
        slow, _ = _inference(model, device, max_seconds, params["profile"], params["threads"])
        mb = (size or 0) / 1_000_000
        low += .025 + mb / 160 + .0009 * min_seconds + fast * .85
        high += (.35 if not seconds else .18) + mb / 60 + .004 * max_seconds + slow * 1.35
        clips += windows
        total += 1
    startup = 0 if warm or not total else 2 if model == "clap" else (16 if device == "cuda" else 4) + (3 if model == "large" else 1)
    return dict(total=total, low=round(low,2), high=round(high,2), unknown=unknown, windows=clips,
                startup=startup, model=model, device=device, queued=queue_size, warm=warm)
