"""Staged 2.9 UI, temporary profile, tiny local non-musical QA fixture only."""
from pathlib import Path
import os
import tempfile
import subprocess

desktop=Path(__file__).resolve().parent/"desktop"
exe=desktop.parent/"dist"/"SoundShelf Preview"/"SoundShelf Studio.exe"

def run():
    assert (exe.parent/"resources/app/music-qa.js").is_file()
    with tempfile.TemporaryDirectory(prefix="ShelfMusic-",ignore_cleanup_errors=True) as td:
        base=Path(td).resolve()
        os.environ["SOUNDSHELF_DATA"]=str(base/"qa-data")
        os.environ["SOUNDSHELF_MUSIC_QA"]="1"
        os.environ.pop("SOUNDSHELF_START_PANEL",None)
        import catalog,tasks
        assert catalog.DATA==base/'qa-data'
        db=catalog.connect()
        tasks.init(db)
        from test_music_store import seed
        seed(db,base/'Signals')
        original={f:f.read_bytes() for f in (base/'Signals').glob('*.wav')}
        db.close()
        log=desktop/'music-check.txt'
        log.write_text('',encoding='utf8')
        startup=subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow=subprocess.SW_HIDE
        p=subprocess.run([exe,'--shelf-test'],cwd=desktop,timeout=80,startupinfo=startup)
        output=log.read_text(encoding='utf8')
        print(output)
        assert p.returncode==0 and output.rstrip().endswith('UI OK')
        db=catalog.connect()
        assert db.execute('SELECT count(*) FROM music_reports WHERE checked IS NOT NULL').fetchone()[0]==4
        assert db.execute('SELECT count(*) FROM music_reports WHERE bpm=60').fetchone()[0]==1
        assert db.execute('SELECT sum(state) FROM files').fetchone()[0]==0
        db.close()
        for path,body in original.items():
            assert path.read_bytes()==body
        with log.open('a',encoding='utf8') as out:
            out.write('Source bytes, CLAP state and music reports verified\nQA OK\n')

if __name__=='__main__':
    run()
