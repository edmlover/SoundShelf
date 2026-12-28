"""Staged 3.1 UI, temporary profile, tiny local non-musical QA fixture only."""
from pathlib import Path
import os
import tempfile
import subprocess

desktop=Path(__file__).resolve().parent/"desktop"
exe=desktop.parent/"dist"/"SoundShelf Preview"/"SoundShelf Studio.exe"

def run():
    assert (exe.parent/"resources/app/dep-qa.js").is_file()
    with tempfile.TemporaryDirectory(prefix="ShelfDep-",ignore_cleanup_errors=True) as td:
        base=Path(td).resolve()
        os.environ["SOUNDSHELF_DATA"]=str(base/"qa-data")
        os.environ["SOUNDSHELF_DEP_QA"]="1"
        os.environ.pop("SOUNDSHELF_START_PANEL",None)
        import catalog,tasks
        assert catalog.DATA==base/'qa-data'
        db=catalog.connect()
        tasks.init(db)
        from test_music_store import seed
        seed(db,base/'Signals')
        original={f:f.read_bytes() for f in (base/'Signals').glob('*.wav')}
        import shutil, project_usage as usage
        media=base/'Media'
        media.mkdir()
        first,second=sorted(original)[:2]
        shutil.copy2(first,media/'01 Reused.wav')
        shutil.copy2(second,media/'02 Chord FX.wav')
        (media/'03 Edited.wav').write_bytes(b'changed')
        export=base/'Export'
        export.mkdir()
        usage.ingest(db,f"SS1\t{base/'Test.rpp'}\n1\t{first}\n3\t{media/'01 Reused.wav'}\n2\t{media/'02 Chord FX.wav'}\n1\t{media/'03 Edited.wav'}\n")
        db.close()
        log=desktop/'dep-check.txt'
        log.write_text('',encoding='utf8')
        startup=subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow=subprocess.SW_HIDE
        p=subprocess.run([exe,'--shelf-test'],cwd=desktop,timeout=80,startupinfo=startup)
        output=log.read_text(encoding='utf8')
        print(output)
        assert p.returncode==0 and output.rstrip().endswith('UI OK')
        db=catalog.connect()
        assert db.execute('SELECT count(*) FROM projects').fetchone()[0]==2
        assert db.execute('SELECT count(*) FROM project_refs').fetchone()[0]==4
        assert len(list(export.glob('*/Media/*.wav')))==2
        import json
        manifest=json.loads(next(export.glob('*/manifest.json')).read_text(encoding="utf8"))
        assert manifest['unmatched']==1 and all(m['seconds']>0 for m in manifest['media'])
        assert db.execute('SELECT sum(state) FROM files').fetchone()[0]==0
        db.close()
        for path,body in original.items():
            assert path.read_bytes()==body
        with log.open('a',encoding='utf8') as out:
            out.write('Source bytes, CLAP state and media archive and FL references verified\nQA OK\n')

if __name__=='__main__':
    run()
