"""Rebuild preview.dll with Python 3.11 and Visual Studio x64 C++ Build Tools.

Run .venv\\Scripts\\python.exe native_stretch\\build.py from SoundDesign.
Only needed for a rebuild of the native DSP. The app uses the packaged DLL.
"""
import hashlib
import io
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
# Official upstream tags Signalsmith Stretch 1.4.0 and Signalsmith Linear 0.6.6.
DEPENDENCIES = [
    ("signalsmith-stretch", "a670068d9aeb64913331d5cc29337b19a457a7df",
     "948b8382bb13f316d13536cdfe06111789a538e8fee7f7a531ee2aec94de1747",
     {"signalsmith-stretch.h": "signalsmith-stretch.h"}),
    ("linear", "7bb1c8f36794d6980080ce817c91f8da8fe56a66",
     "07dfbe843844f6f15b732e6f7e53c9fcfc9f224b2581e4fc572b7ef922037034",
     {"fft.h": "signalsmith-linear/fft.h", "stft.h": "signalsmith-linear/stft.h"}),
]


def headers(directory):
    licenses = []
    for project, commit, expected, files in DEPENDENCIES:
        url = f"https://codeload.github.com/Signalsmith-Audio/{project}/tar.gz/{commit}"
        with urlopen(url, timeout=30) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Upstream archive hash mismatch for {project}")
        with tarfile.open(mode="r:gz", fileobj=io.BytesIO(data)) as src:
            prefix = f"{project}-{commit}/"
            for name, dest in files.items():
                target = directory / dest
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(src.extractfile(prefix + name).read())
            license_text = src.extractfile(prefix + "LICENSE.txt").read().decode("utf-8")
            licenses.append(f"https://github.com/Signalsmith-Audio/{project}/tree/{commit}\n\n{license_text}")
    return "\n\n".join(licenses)


def build():
    finder = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    path = subprocess.check_output([finder, "-latest", "-products", "*", "-requires",
                                   "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                                   "-property", "installationPath", "-utf8"]).decode("utf-8").strip()
    setup = Path(path) / "VC/Auxiliary/Build/vcvars64.bat"
    if not setup.is_file():
        raise RuntimeError("Visual Studio x64 Build Tools not found")
    with tempfile.TemporaryDirectory(prefix="soundshelf-dsp-") as tmp:
        directory = Path(tmp)
        notices = headers(directory)
        (directory/"preview.cpp").write_bytes((ROOT/"preview.cpp").read_bytes())
        # Static runtime, no named import library or VC redistributable at run time.
        cmd = (f'call "{setup}" >nul && cl /nologo /MT /O2 /EHsc /std:c++17 /utf-8 '
               '/DNOMINMAX /DNDEBUG /LD preview.cpp /link /Brepro /OUT:preview.dll')
        subprocess.run(cmd, cwd=directory, shell=True, check=True)
        (ROOT/"preview.dll").write_bytes((directory/"preview.dll").read_bytes())
        (ROOT/"LICENSES.txt").write_text(notices, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build()
