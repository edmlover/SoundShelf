$ErrorActionPreference = "Stop"
& .venv\Scripts\pyinstaller.exe --noconfirm --windowed --onedir --name SoundShelf --icon SoundShelf.ico --collect-binaries onnxruntime app.py
if ($LASTEXITCODE -ne 0) { throw "Build failed" }
New-Item -ItemType Directory -Force -Path dist\SoundShelf\models | Out-Null
Copy-Item models\clap_audio.onnx,models\labels.npz dist\SoundShelf\models
