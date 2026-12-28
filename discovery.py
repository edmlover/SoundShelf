"""Read-only hybrid retrieval. Only vector rows from the selected model participate."""
import heapq
import re
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

import acoustic_rank
import library
import semantic_text
from catalog import HOME
from model_backend import TIERS

LIMIT = 50
BATCH = 512


@lru_cache(maxsize=6)
def bank(model):
    path = HOME / "models"
    source = path / ("labels.npz" if model == "clap" else f"clap2-labels/{model}.npz")
    with np.load(source) as labels:
        center = np.stack([labels[n] for n in labels.files]).mean(axis=0)
    with np.load(path / "discovery" / (model+".npz")) as detail:
        aliases = [(word,i) for i,words in enumerate(detail["aliases"]) for word in words.split("|")]
        return center, sorted(aliases,key=lambda x:-len(x[0])), detail["vectors"]


def intent(text, model):
    query = semantic_text.parse(text, model) if text else dict(terms=[], exclude=[], concepts=[], vector=None)
    center, aliases, vectors = bank(model)
    phrase = re.sub(r"[的\s]", "", query.get("positive", ""))
    matched = {}
    for word,i in aliases:
        if word in phrase:
            matched.setdefault(i,word)
            phrase = phrase.replace(word," ")
    vector = query["vector"]
    if matched:
        specific = vectors[list(matched)].mean(axis=0)
        vector = specific if vector is None else .68*specific + .32*vector
        query["concepts"] = list(dict.fromkeys([*matched.values(),*query["concepts"]]))
    if vector is not None:
        # Remove the common sound-prompt component. Different tiers have very
        # different absolute cosine baselines (especially CLAP vs CLAP2).
        contrast = vector / max(1e-8,np.linalg.norm(vector)) - center
        query["vector"] = contrast / max(1e-8,np.linalg.norm(contrast))
    return query


def matcher(words):
    variants = []
    for word in words:
        term = re.escape(word.lower().strip())
        if not term:
            continue
        if term[0].isascii() and term[0].isalnum():
            term = r"(?<![a-z])" + term
        if term[-1].isascii() and term[-1].isalnum():
            term += r"(?:s|es|ing|ed)?(?![a-z])"
        variants.append(term.replace(r"\ ", r"[\W_]*"))
    return re.compile("|".join(variants) or r"(?!)").search


def metadata(query):
    groups = [matcher(words) for words in query["terms"]]
    avoid = matcher(query["exclude"]) if query["exclude"] else None
    camel = re.compile(r"([a-z])([A-Z])")
    def score(value):
        if not groups and not avoid:
            return 0.
        value = camel.sub(r"\1 \2",value).lower()
        if avoid and avoid(value):
            return None
        return sum(bool(match(value)) for match in groups)/max(1,len(groups))
    return score


def source(offline, model):
    # The legacy vector is invalidated by the scanner on any file change.
    join = " LEFT JOIN vectors v ON f.id=v.id AND f.state=1"
    args = []
    if model != "clap":
        join = " LEFT JOIN model_vectors v ON f.id=v.fid AND f.stamp=v.stamp AND v.model=?"
        args.append(model)
    where = " WHERE f.missing=0" + " AND f.root!=?"*len(offline)
    return " FROM files f"+join+where, [*args,*offline]


def unpack(blob, dim):
    if not blob or len(blob)!=2*dim:
        return None
    v = np.frombuffer(blob,dtype="<f2").astype("f")
    n = np.linalg.norm(v)
    return v/n if np.isfinite(n) and n>1e-7 else None


def search(db, p, encode, cancelled=lambda:False, progress=lambda *args:None):
    model, path = p["model"], p.get("path")
    text = p.get("text","").strip()
    if model not in ("clap",*TIERS):
        raise ValueError("未知检索模型")
    if len(text)>200:
        raise ValueError("搜索描述请控制在 200 字以内")
    def check():
        if cancelled():
            raise InterruptedError("已取消搜索")
    check()
    progress("解析搜索条件",0,0)
    q = intent(text,model)
    prompt = q["vector"]
    if not path and prompt is None and not q["terms"]:
        raise ValueError("请输入想找的声音或选择一条参考音频")
    dim = bank(model)[0].size
    offline = [r["path"] for r in library.locations(db) if not r["online"]]
    sql, args = source(offline,model)
    total, available = db.execute("SELECT count(*),count(CASE WHEN length(v.v)=? THEN 1 END)"+sql,[2*dim,*args]).fetchone()
    output = dict(model=model,rows=[],analyzed=available,total=total,concepts=q["concepts"],cached=False,reranked=0)
    ref = own = None
    if path:
        if not available:
            for other in ('clap',*TIERS):
                if other==model:
                    continue
                check()
                alt, values = source(offline,other)
                if db.execute("SELECT 1"+alt.replace("LEFT JOIN","JOIN")+" AND length(v.v)=? AND f.path!=? LIMIT 1",
                              [*values,2*bank(other)[0].size,path]).fetchone():
                    output["alternative"] = other
                    break
            return output
        try:
            info = Path(path).stat()
        except OSError as exc:
            raise ValueError("参考音频不可用，请检查路径或磁盘连接") from exc
        item = db.execute("SELECT f.id,f.size,f.stamp,v.v"+sql+" AND f.path=?",[*args,path]).fetchone()
        if item:
            own = item[0]
            if (item[1],item[2])==(info.st_size,info.st_mtime_ns):
                ref = unpack(item[3],dim)
                output["cached"] = ref is not None
        if available==1 and output["cached"]:
            return output
        if ref is None:
            check()
            progress("正在提取参考音频特征",0,0)
            ref,output["cached"] = encode(path, p, info, cancelled)
            if ref is None:
                return {"needsRuntime":True}
    check()
    score_index = metadata(q)
    # Avoid leaking the library root name into every result. Include subfolders,
    # hand corrections and tags. Cross-model auto-predictions stay out of metadata.
    fields = """substr(f.path,length(f.root)+2)||' '||f.pack||' '||f.tags||' '||
        coalesce(nullif(f.custom,''),nullif(f.cat,''),'')||' '||
        coalesce(nullif(f.fixed,''),nullif(f.mat,''),'')""" if text else "''"
    if path:
        sql += " AND length(v.v)=?"
        args.append(2*dim)
    count = available if path else total
    progress("匹配在线素材",0,count)
    cursor = db.execute("SELECT f.id,v.v,"+fields+sql,args)
    heap = []
    done = 0
    invalid = 0
    while batch := cursor.fetchmany(BATCH):
        check()
        hits = []
        vectors = []
        for fid,blob,meta in batch:
            # Never fall back to filename-only matching for reference queries.
            if fid==own:
                continue
            boost = score_index(meta or "")
            if boost is None:
                continue
            v = unpack(blob,dim) if path or prompt is not None else None
            if v is None:
                if blob and len(blob)==2*dim and (path or prompt is not None):
                    invalid += 1
                if path or not boost:
                    continue
                hits.append((fid,boost,None))
            else:
                hits.append((fid,boost,len(vectors)))
                vectors.append(v)
        if vectors:
            block = np.stack(vectors)
            if prompt is not None:
                sound = np.einsum('ij,j->i',block,prompt)
            if path:
                similarity = np.einsum('ij,j->i',block,ref)
        for fid,boost,i in hits:
            if i is None:
                score, origin = .57*boost,"index"
            else:
                origin = "both" if boost else "audio"
                relevance = 0.
                if prompt is not None:
                    margin = float(sound[i])
                    if not path and margin<=0 and not boost:
                        continue
                    relevance = math.tanh(max(0.,margin)*2.25)
                if path:
                    score = float(similarity[i])
                    if text and (q["terms"] or prompt is not None):
                        score = .7*score + .3*(.6*relevance+.4*boost if prompt is not None else boost)
                else:
                    score = .48*relevance + .52*boost
            hit = (min(1.,score),-fid,origin)
            if len(heap)<LIMIT:
                heapq.heappush(heap,hit)
            elif hit>heap[0]:
                heapq.heapreplace(heap,hit)
        done += len(batch)
        if done>=count or done%(8*BATCH)==0:
            progress("匹配在线素材",done,count)
    output["analyzed"] -= invalid
    check()
    if heap:
        by_id = {r["id"]:dict(r) for r in db.execute(
            "SELECT * FROM files WHERE id IN ("+",".join("?" for _ in heap)+")",[-h[1] for h in heap])}
        rows = [dict(by_id[-key],score=score,source=origin) for score,key,origin in sorted(heap,reverse=True)]
        if path and (p.get("transient") or p.get("spectrum")):
            rows, output["reranked"] = acoustic_rank.rerank(path, rows[:30], p.get("transient",0), p.get("spectrum",0),
                cancelled, lambda done,total:progress("比对瞬态和频谱",done,total))
        output["rows"] = rows
    check()
    return output
