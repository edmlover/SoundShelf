"""Staged 2.8 UI, temporary profile, tiny local non-musical QA fixture only."""
from pathlib import Path
import os
import tempfile
import shutil
import subprocess

desktop=Path(__file__).resolve().parent/"desktop"
exe=desktop.parent/"dist"/"SoundShelf Preview"/"SoundShelf Studio.exe"

def run():
    assert (exe.parent/"resources/app/personal-qa.js").is_file()
    fixture=next((desktop/"qa-data/Clips").glob("Destr Glass*.wav"))
    with tempfile.TemporaryDirectory(prefix="ShelfPicks-",ignore_cleanup_errors=True) as td:
        base=Path(td).resolve()
        os.environ["SOUNDSHELF_DATA"]=str(base/"qa-data")
        os.environ["SOUNDSHELF_PERSONAL_QA"]="1"
        os.environ.pop("SOUNDSHELF_START_PANEL",None)
        import catalog,tasks,analyze
        assert catalog.DATA==base/'qa-data'
        db=catalog.connect()
        tasks.init(db)
        # Candidate labels are deliberately different on identical files to test metadata.
        for kind,names in ((catalog.FX,['Glass Impact 01','Glass Impact 02','Glass Crash 03','Wood Hit 04','Metal Scrape 05']),
                           (catalog.MUSIC,['Glass Texture 06'])):
            root=base/kind
            root.mkdir()
            for n in names:
                shutil.copy2(fixture,root/(n+'.wav'))
            catalog.register(db,root,kind,0)
            catalog.scan(db,str(root),kind,0)
        ids=[x[0] for x in db.execute("SELECT id FROM files WHERE name LIKE 'Glass Impact%'")]
        analyze.batch_analyze(db,ids,report=lambda *a,**k:None)
        db.close()
        log=desktop/'personal-check.txt'
        log.write_text('',encoding='utf8')
        startup=subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow=subprocess.SW_HIDE
        p=subprocess.run([exe,'--shelf-test'],cwd=desktop,timeout=80,startupinfo=startup)
        output=log.read_text(encoding='utf8')
        print(output)
        assert p.returncode==0 and output.rstrip().endswith('UI OK')
        db=catalog.connect()
        assert db.execute('SELECT count(*) FROM preferences').fetchone()[0]==0
        assert not db.execute('SELECT * FROM learning_options WHERE enabled=1').fetchone()
        assert db.execute('SELECT count(*) FROM quality_reports').fetchone()[0]>=2
        assert db.execute('SELECT count(*) FROM files WHERE rating=5').fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM vectors').fetchone()[0]==2
        db.close()
        for f in base.glob('*/*.wav'):
            assert f.read_bytes()==fixture.read_bytes()
        with log.open('a',encoding='utf8') as out:
            out.write('Source files, stars, embeddings, opt-out and saved reports verified\nQA OK\n')

if __name__=='__main__':
    run()
