"""Run the staged Electron client against two tiny disposable library roots."""
from pathlib import Path
import tempfile
import os
import shutil
import subprocess
import sys

desktop = Path(__file__).resolve().parent / "desktop"
exe = desktop.parent / "dist" / "SoundShelf Preview" / "SoundShelf Studio.exe"


def run():
    fixture = next((desktop / "qa-data" / "Clips").glob("*.wav"))
    assert (exe.parent / "resources" / "app" / "migration-qa.js").is_file()
    with tempfile.TemporaryDirectory(prefix="SoundShelf-check-", ignore_cleanup_errors=True) as td:
        base = Path(td).resolve()
        os.environ["SOUNDSHELF_DATA"] = str(base/"qa-data")
        os.environ["SOUNDSHELF_MIGRATION_QA"] = "1"
        os.environ.pop("SOUNDSHELF_START_PANEL",None)
        import catalog
        import tasks
        db = catalog.connect()
        tasks.init(db)
        source = base/"旧素材盘"/"Game SFX"
        new = base/"新素材盘"/"Sound FX"
        other = base/"本地"/"Music Samples"
        for folder in (source,other):
            folder.mkdir(parents=True)
            for label in (["Glass 01","Glass 02","Glass 03","Glass 04"] if folder==source else ["Local"]):
                shutil.copy2(fixture,folder/(label+".wav"))
            kind = catalog.FX if folder==source else catalog.MUSIC
            catalog.register(db,folder,kind,0)
            catalog.scan(db,str(folder),kind,0)
        with db:
            db.execute("UPDATE files SET state=1,rating=5,fixed='玻璃',tags='fragile' WHERE root=?",(str(source),))
        db.close()
        shutil.copytree(source,new)
        (new/"Glass 04.wav").unlink()
        os.utime(new/"Glass 03.wav",(1200000000,1200000000))
        source.rename(base/"暂时离线")
        log = desktop/"migration-check.txt"
        log.write_text("", encoding="utf8")
        startup=subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow=subprocess.SW_HIDE
        proc=subprocess.run([exe,"--shelf-test"],cwd=desktop,timeout=70,startupinfo=startup)
        output = log.read_text(encoding="utf8")
        print(output)
        if proc.returncode or not output.rstrip().endswith("QA OK"):
            sys.exit(1)


if __name__=="__main__":
    run()
