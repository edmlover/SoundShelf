from catalog import *
db = connect()
for path,kind in [(r'<PATH_TO_SFX_ROOT>',FX),(r'<PATH_TO_MUSIC_SAMPLES_ROOT>',MUSIC)]:
    root=register(db,path,kind,-1)
    print(path,scan(db,root,kind,-1,report=lambda s:None),flush=True)
