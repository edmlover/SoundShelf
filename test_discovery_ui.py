"""Run only in the staged app with an isolated disposable catalog and test profile."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

desktop = Path(__file__).resolve().parent / "desktop"
exe = desktop.parent/"dist"/"SoundShelf Preview"/"SoundShelf Studio.exe"


def run():
    assert (exe.parent/"resources"/"app"/"discovery-qa.js").is_file()
    clip = next((desktop/"qa-data"/"Clips").glob("*.wav"))
    with tempfile.TemporaryDirectory(prefix="ShelfDiscovery-",ignore_cleanup_errors=True) as td:
        base = Path(td).resolve()
        os.environ["SOUNDSHELF_DATA"] = str(base/"qa-data")
        os.environ["SOUNDSHELF_DISCOVERY_QA"] = "1"
        os.environ.pop("SOUNDSHELF_START_PANEL",None)
        import catalog, analyze, tasks
        assert catalog.DATA == base/"qa-data"
        db = catalog.connect()
        tasks.init(db)
        root = base/"实验音效"
        root.mkdir()
        for name in ("Destruction Glass Shatter 01", "Glass Break 02", "Impact 03", "Bottles Glass Crash 04", "Unsorted 05"):
            shutil.copy2(clip,root/(name+".wav"))
        shutil.copy2(clip,base/"外部参考.wav")
        catalog.register(db,root,catalog.FX,0)
        catalog.scan(db,str(root),catalog.FX,0)
        ids=[r[0] for r in db.execute("SELECT id FROM files WHERE name NOT LIKE '%04.wav' AND name NOT LIKE '%05.wav'")]
        analyze.batch_analyze(db,ids,report=lambda *a,**k:None)
        assert db.execute("SELECT count(*) FROM vectors").fetchone()[0]==3
        if os.environ.get("SOUNDSHELF_TEST_CLAP2"):
            from reference_audio import encode
            from model_backend import Models
            models = Models()
            try:
                v=encode(clip,"xxs",models,dict(device="cpu",threads=2,
                    python=str(desktop.parent/".gpu-bench/Scripts/python.exe"),
                    modelPath=str(desktop.parent/"models/clap2-benchmark/xxs")))
            finally:
                models.close()
            with db:
                db.execute("INSERT INTO model_vectors SELECT id,'xxs',stamp,? FROM files WHERE state=1",
                           (v.astype("f2").tobytes(),))
        db.close()
        log = desktop/"discovery-check.txt"
        log.write_text("",encoding="utf8")
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        proc = subprocess.run([exe,"--shelf-test"],cwd=desktop,timeout=120,startupinfo=startup)
        output=log.read_text(encoding="utf8")
        print(output)
        assert proc.returncode==0 and output.rstrip().endswith("QA OK"),proc.returncode
        db = catalog.connect()
        assert db.execute("SELECT count(*) FROM files").fetchone()[0]==5
        assert db.execute("SELECT count(*) FROM vectors").fetchone()[0]==3
        assert db.execute("SELECT count(*) FROM analysis_runs").fetchone()[0]==0
        db.close()


if __name__=="__main__":
    run()
