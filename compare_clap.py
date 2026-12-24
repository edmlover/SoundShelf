"""Read-only evaluation of the same 180 filename-labelled examples as the pilot."""
import ast,hashlib,time,json,sqlite3,collections
from pathlib import Path
from catalog import DATA
import numpy as np
import torch,open_clip,soundfile as sf
torch.set_num_threads(6)
p=Path('models/clap2L')
with (p/'open_clip_model.safetensors').open('rb') as f:
    assert hashlib.file_digest(f,'sha256').hexdigest()=='a4d87ec550268146248d37ffdfc13ecf069afab4e16da7f652a7873f62aed09e'
hub="local-dir:"+p.absolute().as_posix()
model, prep=open_clip.create_model_from_pretrained(hub)
tok=open_clip.get_tokenizer(hub)
prep=prep()
source=ast.parse(Path('build_labels.py').read_text(encoding='utf8'))
labels=next(ast.literal_eval(n.value) for n in source.body if isinstance(n,ast.Assign) and n.targets[0].id=='materials')
truth=json.loads((DATA/'pilot.json').read_text(encoding='utf8'))
db=sqlite3.connect((DATA/'catalog.db').as_uri()+'?mode=ro',uri=True)
with np.load('models/labels.npz') as bank: old=np.stack([bank['0'+k] for k in labels])
with torch.inference_mode():
    bank=[]
    for descriptions in labels.values():
        t=tok(['the sound of '+x for x in descriptions])
        e=model.encode_text(t,normalize=True).mean(0)
        bank.append(e/e.norm())
    bank=torch.stack(bank)
    print('Ready',bank.shape,flush=True)
    stats={k:collections.Counter() for k in labels}
    total=0; start=time.monotonic()
    for fid,label in truth.items():
        path,vec=db.execute('select path,v from files join vectors using(id) where id=?',(fid,)).fetchone()
        with sf.SoundFile(path) as f:
            rate=f.samplerate
            a=f.read(rate*30,dtype='float32',always_2d=True)
        first=max(0,int(np.argmax(np.abs(a).max(1)>.0001))-rate//20)
        x=torch.from_numpy(a[first:first+10*rate].T.copy())
        features=prep((x,rate))
        v=model.encode_audio({k:val[None] for k,val in features.items()},normalize=True)
        for method,scores in [('clap2', (bank@v[0]).numpy()),('old', old@np.frombuffer(vec,np.float16).astype('f'))]:
            for n in (3,8):
                name=list(labels)[int(scores[:n].argmax())]
                stats[label][method+str(n)]+=int(name==label)
        total+=1
        if total%20==0: print(total,round(time.monotonic()-start,1),flush=True)
    print(json.dumps(stats,ensure_ascii=False))
    Path('comparison.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf8')
