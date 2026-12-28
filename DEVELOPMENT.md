# 开发与构建

[版本规则](VERSIONING.md) · [开发路线](ROADMAP.md) · [使用手册](STUDIO.md)

当前客户端位于 `desktop`，通过标准输入输出与 `engine.py` 通信。根目录的 PySide 入口和 build.ps1 供旧版参考。ReaperFlow 可独立打开，不需要运行 SoundShelf。

## Windows x64 环境

准备 Python 3.11、Node.js、npm 和 Visual Studio x64 C++ Build Tools。在仓库根目录运行 PowerShell。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix desktop ci
.\.venv\Scripts\python.exe native_stretch\build.py
```

首次编译会联网获取固定版本并校验 Signalsmith 源码。也可从同版便携包的 `resources/engine/_internal/native_stretch` 复制 preview.dll 到 native_stretch 目录。

将同版便携包 `resources/engine/models/clap_audio.onnx` 复制到 `models`。也可从[上游](https://huggingface.co/DeafBoyAudio/audio-compass-models/tree/main) 获取，按[第三方说明](THIRD_PARTY.md) 校验 SHA-256。标签和检索向量已在仓库内，无需重新生成。CLAP2 完整权重可在客户端内另行配置。

```powershell
Push-Location desktop
node assets.js
Pop-Location
npm.cmd --prefix desktop start
```

## 回归与打包

```powershell
npm.cmd --prefix desktop test
.\.venv\Scripts\python.exe -X utf8 -m unittest test_stretch test_spectral test_semantic_text test_preference test_quality test_music_store test_rhythm29 test_key29 test_design test_dependencies
node desktop/build.js --stage --test
.\.venv\Scripts\python.exe -X utf8 test_dep_ui.py
.\.venv\Scripts\python.exe -X utf8 test_design_ui.py
```

界面测试使用隔离的临时数据和 `dist/SoundShelf Preview`。本地音频样本、额外模型和 DAW 工程不在仓库中。关闭旧版后运行 `node desktop/build.js`，完整便携目录生成于 `dist/SoundShelf Studio`。发布时另附第三方许可、使用说明及独立的 ReaperFlow 预演工具。

## 测试边界

v0.9.0 在开发机通过 88 项本地测试及工程依赖、分层和窄窗回归。真实工程的媒体复制、恢复和大规模 SSD 测试见[路线图](ROADMAP.md)。
