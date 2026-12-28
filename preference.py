"""Read-only, on-demand preference profiles. No training files or model downloads."""
from collections import Counter, defaultdict
import heapq
import re

import numpy as np

import library
from catalog import FX, MUSIC
from discovery import bank, unpack
from model_backend import TIERS

SCENES = {"all": None, "fx": FX, "music": MUSIC}
LIMIT = 50
BATCH = 512
_TAGS = re.compile(r"[\s#，,、;；|/]+")
_WEIGHTS = {"类别": .34, "材质": .30, "素材包": .16, "标签": .20}


def _features(r):
    """Use human corrections before filename labels, then same-model predictions."""
    for field, value in (("类别", r["cat"]), ("材质", r["mat"]), ("素材包", r["pack"])):
        if value and value not in ("未分类", "未定"):
            yield field, value
    if r["tags"]:
        for tag in dict.fromkeys(_TAGS.split(r["tags"].casefold())):
            if tag:
                yield "标签", tag


def _weight(r):
    vote = r["vote"]
    if vote:
        return 1.25 if vote > 0 else -1.25
    if r["rating"]:
        return {1: -1., 2: -.7, 4: .7, 5: 1.}[r["rating"]]
    # Frequency is capped: repeated auditions can be comparisons, not likes.
    habits = .04 * min(4,r["plays"] or 0) + .14 * bool(r["baskets"]) + .22 * bool(r["drags"])
    return min(.65,.35 + .1*(r["uses"]-1)) if r["uses"] else min(.33,habits)


class _Profile:
    def __init__(self):
        self.features = Counter()
        self.weight = 0.
        self.vector = None

    def add(self, r, weight, vector):
        for feature in _features(r):
            self.features[feature] += weight
        if vector is not None:
            if self.vector is None:
                self.vector = np.zeros_like(vector)
            self.vector += vector * weight
            self.weight += weight


class _Taste:
    """Keep explicit approvals, implicit approvals and rejections separate per scene."""
    def __init__(self):
        self.yes, self.weak, self.no = _Profile(), _Profile(), _Profile()

    def prepare(self):
        direct, weak = self.yes.weight, self.weak.weight
        # Bound the combined influence of many implicit examples on the audio centroid.
        cap = min(1., .30 * direct / weak) if direct and weak else 1.
        self.pos = None
        if direct or weak:
            self.pos = ((self.yes.vector if direct else 0) +
                        (self.weak.vector * cap if weak else 0)) / (direct + weak * cap)
            if not direct:
                self.pos *= .60
        self.neg = self.no.vector / self.no.weight if self.no.weight else None

    def score(self, row, vector):
        reasons = []
        index = penalty = 0.
        # A list of tags counts once. Adding arbitrary tags cannot inflate affinity.
        matches = {}
        for field, value in _features(row):
            key = field, value
            like = self.yes.features[key]
            interest = self.weak.features[key]
            dislike = self.no.features[key]
            penalty = max(penalty, _WEIGHTS[field] * dislike / (dislike + .5))
            if like or interest:
                support = like + min(.33, interest)
                gain = _WEIGHTS[field] * support / (support + dislike + .45)
                text = ("偏好" if like else "使用过的") + field + "「" + value + "」"
                if gain > matches.get(field, (0.,))[0]:
                    matches[field] = gain, text
        for gain, explanation in sorted(matches.values(), reverse=True):
            index += gain
            reasons.append(explanation)
        audio = 0.
        if vector is not None:
            if self.pos is not None:
                audio = max(0., float(vector @ self.pos))
            if self.neg is not None:
                penalty += .40 * max(0., float(vector @ self.neg))
        if audio > 0.:
            reasons.insert(0, "声音接近偏好样本" if self.yes.weight else "声音接近使用过的素材")
            basis = "both" if index else "audio"
        elif index:
            basis = "index"
        else:
            return -penalty, "cold", ["探索不同的声音"]
        # Combine independent positive evidence. Technical flags never affect affinity.
        score = .86 * audio + (1 - .86 * audio) * index - penalty
        if penalty > .12:
            reasons = reasons[:2] + ["参考负反馈降权"]
        return score, basis, reasons[:3]


def _scope(db, scene):
    cond = ["f.missing=0"]
    args = []
    if SCENES[scene]:
        cond.append("f.kind=?")
        args.append(SCENES[scene])
    for root in library.locations(db):
        if not root["online"]:
            cond.append("f.root!=?")
            args.append(root["path"])
    return " WHERE " + " AND ".join(cond), args


def recommend(db, p, cancelled=lambda: False, progress=lambda done,total: None):
    """Read the caller's catalog snapshot, retaining only bounded candidate pools."""
    model, scene = p.get("model", "clap"), p.get("scene", "all")
    if model not in ("clap", *TIERS) or scene not in SCENES:
        raise ValueError("未知的推荐模型或使用场景")

    def check():
        if cancelled():
            raise InterruptedError("已取消推荐")

    check()
    progress(0, 0)
    where, args = _scope(db, scene)
    size = db.execute("SELECT count(*) FROM files f" + where, args).fetchone()[0]
    rated = "(coalesce(t.vote,0)!=0 OR coalesce(f.rating,0) IN (1,2,4,5)"
    if p.get("behavior") is True:
        rated += """ OR (coalesce(f.rating,0)=0 AND
                    (coalesce(t.plays,0)>=3 OR coalesce(t.baskets,0)>0 OR coalesce(t.drags,0)>0))"""
    if p.get("useProjects") is True:
        rated += " OR (coalesce(f.rating,0)=0 AND u.uses>0)"
    rated += ")"
    cols = """SELECT f.id,f.kind,f.pack,f.tags,f.rating,t.vote,t.plays,t.drags,t.baskets,
            coalesce(nullif(f.custom,''),nullif(f.cat,''),CASE WHEN f.state=1 AND f.analysis_model=? THEN f.guess END) cat,
            coalesce(nullif(f.fixed,''),nullif(f.mat,''),CASE WHEN f.state=1 AND f.analysis_model=? THEN f.candidate END) mat,"""
    source = " FROM files f LEFT JOIN preferences t ON t.fid=f.id"
    if p.get("useProjects") is True:
        source += " LEFT JOIN (SELECT fid,count(*) uses FROM project_refs GROUP BY fid) u ON u.fid=f.id"
        cols += "coalesce(u.uses,0) uses,"
    else:
        cols += "0 uses,"
    base = cols + "NULL vec" + source + where
    base_args = [model, model, *args]
    if model == "clap":
        source += " LEFT JOIN vectors v ON f.state=1 AND v.id=f.id"
    else:
        source += " LEFT JOIN model_vectors v ON v.fid=f.id AND v.model=? AND v.stamp=f.stamp"
        args.insert(0,model)
    sql = cols + "v.v vec" + source + where
    args = [model, model, *args]
    dim = bank(model)[0].size
    profiles = defaultdict(_Taste)
    positive = negative = implicit = vectors = done = 0
    progress(0, size)
    for r in db.execute(sql + " AND " + rated, args):
        if done % BATCH == 0:
            check()
            if done:
                progress(done, size)
        done += 1
        taste = profiles[r["kind"]]
        weight = _weight(r)
        vector = unpack(r["vec"], dim)
        if weight < 0:
            negative += 1
            profile = taste.no
        else:
            positive += 1
            weak = not r["vote"] and not r["rating"]
            implicit += int(weak)
            vectors += int(vector is not None)
            profile = taste.weak if weak else taste.yes
        profile.add(r, abs(weight), vector)
    for taste in profiles.values():
        taste.prepare()
    total = size - done
    check()
    progress(done, size)
    heap, groups = [], {}
    # On cold start no vector reads are necessary.
    if not any(taste.pos is not None or taste.neg is not None for taste in profiles.values()):
        sql, args = base, base_args
    for r in db.execute(sql + " AND NOT " + rated, args):
        done += 1
        if done % BATCH == 0:
            check()
            progress(done, size)
        taste = profiles.get(r["kind"])
        if taste:
            score, basis, reasons = taste.score(r, unpack(r["vec"], dim))
        else:
            score, basis, reasons = 0., "cold", ["探索不同的声音"]
        # Stable tie-breaking plus a representative for each pack and category.
        hit = (score, basis != "cold", -r["id"], basis, reasons)
        if len(heap) < LIMIT:
            heapq.heappush(heap, hit)
        elif hit > heap[0]:
            heapq.heapreplace(heap, hit)
        group = r["kind"], r["pack"], r["cat"], r["mat"]
        if group not in groups or hit > groups[group]:
            groups[group] = hit
        if len(groups) > LIMIT*4:
            groups = dict(heapq.nlargest(LIMIT*2, groups.items(), key=lambda pair:pair[1]))
    check()
    progress(size, size)
    # On equal scores show one per group before filling with variants.
    pool = {x[2]:x for x in heap}
    reps = {x[2]:x for x in groups.values()}
    pool.update(reps)
    best = heapq.nlargest(LIMIT, pool.values(), key=lambda x:(x[0], x[1], x[2] in reps, x[2]))
    rows = []
    if best:
        keys = [-x[2] for x in best]
        by_id = {r["id"]:dict(r) for r in db.execute(
            "SELECT * FROM files WHERE id IN (" + ",".join("?" for _ in keys) + ")",keys)}
        for score, _, key, basis, reasons in best:
            rows.append(dict(by_id[-key], basis=basis, reasons=reasons,
                             affinity=None if basis=="cold" else min(1.,max(0.,score))))
    return dict(rows=rows, model=model, scene=scene, positive=positive, negative=negative,
                implicit=implicit, vectors=vectors, total=total)
