from analyze import *
import random,json
db=connect()
rng=random.Random(2026)
truth={}
for m,pref in zip(["木头","玻璃","石头"],["WOOD","GLAS","ROCK"]):
    candidates=[r[0] for r in db.execute("SELECT id FROM files WHERE name GLOB ? AND mat=? AND kind=? ORDER BY path",(pref+"*",m,FX))]
    print(m,len(candidates))
    truth.update(dict.fromkeys(rng.sample(candidates,min(60,len(candidates))),m))
ids=list(truth)
for m in ("底鼓","军鼓","踩镲","贝斯","合成器","鼓组"):
    ids.extend(r[0] for r in db.execute("SELECT id FROM files WHERE cat=? AND kind!=? ORDER BY path LIMIT 40",(m,FX)))
for pack, in db.execute("SELECT DISTINCT pack FROM files ORDER BY pack"):
    rows=[r[0] for r in db.execute("SELECT id FROM files WHERE pack=? ORDER BY path",(pack,))]
    ids.extend(rng.sample(rows,min(5,len(rows))))
ids=list(dict.fromkeys(ids))
(DATA/"pilot.json").write_text(json.dumps(truth),encoding="utf8")
batch_analyze(db,ids)

