import json
from collections import Counter
from analyze import *
db=connect()
truth=json.loads((DATA/"pilot.json").read_text(encoding="utf8"))
with np.load(HOME/"models/labels.npz") as labels:
    bank=np.stack([labels["0"+m] for m in ["木头","玻璃","石头"]])
counts=Counter()
for fid,label in truth.items():
    row=db.execute("select v from vectors where id=?",(fid,)).fetchone()
    if row:
        prediction=["木头","玻璃","石头"][int(np.argmax(bank@np.frombuffer(row[0],np.float16).astype("f")))]
        counts[label,prediction]+=1
print(counts)
print("Match",sum(n for (a,b),n in counts.items() if a==b),"/",sum(counts.values()))
print("Status", [tuple(r) for r in db.execute("SELECT kind,state,count(*),sum(warning!='') FROM files GROUP BY kind,state")])
