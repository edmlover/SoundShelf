"""Verify the staged 2.7 client in a temporary profile. Only reuse the existing QA SFX."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np
import soundfile as sf

desktop=Path(__file__).resolve().parent/'desktop'
exe=desktop.parent/'dist'/'SoundShelf Preview'/'SoundShelf Studio.exe'


def run():
    assert (exe.parent/'resources/app/inspector-qa.js').is_file()
    clip=next((desktop/'qa-data/Clips').glob('Destr Glass*.wav'))
    with tempfile.TemporaryDirectory(prefix="ShelfInspector-",ignore_cleanup_errors=True) as td:
        base=Path(td).resolve()
        os.environ["SOUNDSHELF_DATA"]=str(base/"qa-data")
        os.environ["SOUNDSHELF_INSPECT_QA"]="1"
        os.environ.pop("SOUNDSHELF_START_PANEL",None)
        import catalog,tasks
        assert catalog.DATA==base/'qa-data'
        folder=base/'玻璃碎裂'
        folder.mkdir()
        for n in (1,2):
            shutil.copy2(clip,folder/f'Glass Shatter 0{n}.wav')
        db=catalog.connect()
        tasks.init(db)
        catalog.register(db,folder,catalog.FX,0)
        catalog.scan(db,str(folder),catalog.FX,0)
        db.close()
        log=desktop/'inspector-check.txt'
        log.write_text('',encoding='utf8')
        startup=subprocess.STARTUPINFO()
        startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow=subprocess.SW_HIDE
        proc=subprocess.run([exe,'--shelf-test'],cwd=desktop,timeout=65,startupinfo=startup)
        output=log.read_text(encoding='utf8')
        print(output)
        assert proc.returncode==0 and output.rstrip().endswith("UI OK"),proc.returncode
        info=json.loads((catalog.DATA/'test-clip.json').read_text(encoding='utf8'))
        result=Path(info['path'])
        assert result.is_relative_to(catalog.DATA/'Clips')
        original,rate=sf.read(clip,dtype='float32',always_2d=True)
        saved,rate2=sf.read(result,dtype='float32',always_2d=True)
        a,b=(int(n*len(original)) for n in info['region'])
        assert rate==rate2 and 0<a<b<len(original)
        np.testing.assert_array_equal(original[a:b],saved)
        for f in folder.glob('*.wav'):
            assert f.read_bytes()==clip.read_bytes()
        message=f'Unaltered export matches original frames [{a}, {b}) at {rate} Hz\nQA OK\n'
        print(message)
        with log.open('a',encoding='utf8') as f:
            f.write(message)


if __name__=='__main__':
    run()
