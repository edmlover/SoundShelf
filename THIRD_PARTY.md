# 第三方组件

- 内置音频编码器来自 [DeafBoyAudio/audio-compass-models](https://huggingface.co/DeafBoyAudio/audio-compass-models)，基于 [LAION CLAP](https://github.com/LAION-AI/CLAP)。见 [Apache 2.0 许可证](LICENSE-CLAP)。clap_audio.onnx 的 SHA-256 为 `6e1bb909c2e8880e0714f97c075a3661f710cf020795de0f317d16bd502666bc`。
- CLAP2 的五档完整模型均为可选项，不随便携包分发。下载或挂载前请查看 [LAION](https://huggingface.co/laion) 对应模型的说明。
- 变速和移调使用 Signalsmith Stretch 与 Linear。见 [许可与版权信息](native_stretch/LICENSES.txt)。
- Electron 与 Chromium 声明随程序根目录的 LICENSE 和 LICENSES.chromium.html 分发。Manrope、IBM Plex Mono 字体和 Lucide 图标的许可证随 resources/app 分发。
- Python 引擎依赖包括 NumPy、ONNX Runtime、SoundFile、SoundDevice 及 soxr。版本见 [依赖清单](requirements.txt)。
