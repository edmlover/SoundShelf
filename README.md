**新版已迁移至 Electron。** [使用 SoundShelf Studio](STUDIO.md) · [启动新版](dist/SoundShelf%20Studio/SoundShelf%20Studio.exe)。下文保留旧版说明。

# SoundShelf 本地声音素材库

双击 [SoundShelf.exe](dist/SoundShelf/SoundShelf.exe)。程序需要旁边的 `models` 和 `_internal`，移动时请复制整个 `dist\SoundShelf` 文件夹。本机版在 Windows x64 上运行，不需要 ChatGPT、API 密钥、联网或单独安装 Python。试用范围是 D 盘两个目录，原件没有移动、转码或写入标签。

## 在 DAW 旁边使用

1. 选择左侧游戏音效或音乐采样，也可以直接点素材包。按 Ctrl+F，试试 `玻璃 破碎`、`木头 门窗`、`kick`。空格分隔的词要全部匹配。按回车进入列表，↑ ↓ 切换，空格播放或暂停，回车从头重播。勾选自动试听后，切换行时直接播放。
2. 点击置顶，缩窄窗口可隐藏左侧栏。选好后从列表拖到 REAPER 编曲区或 FL Studio Playlist。列表支持多选，始终给 DAW 原文件路径。如果导入失败，确认两个程序用同一权限运行，再勾选“转 WAV”，按住右下角“拖到 DAW”按钮拖出。
3. 波形单击定位，拖动选择区间，Esc 清除。用右侧“拖出片段”生成 32 位浮点 WAV，保留原采样率和声道数。试听音量只影响播放。超过两声道时只试听前两声道。大文件转换期间可能短暂等待。
4. 按 1–5 评星，再按同一星数或 0 清除。4–5 星进入“我的精选”。右键可编辑本地分类、材质和个人标签，清空手动分类或材质后恢复自动结果。手动填“未定”可以屏蔽错误的材质推断。
5. 点击“分析素材”可分析选中行、当前筛选结果中的待分析项，或继续全库分析。停止后保留已保存进度。右下角进度以条目计。分析完成后重新搜索或重置，可更新筛选和排序。右键也能单独分析。未分析文件仍能试听和拖出。

## 哪些结果值得参考

- **分类与材质**优先级为手动修正、明确的命名线索、模型候选。命名规则覆盖一部分常见 UCS 前缀和中英文关键词，没有实现完整 UCS 字典。材质前的 ≈ 表示模型推测。“听音候选”是 8 种材料里最接近的 3 种，即使录音里没有这些材质也可能出现。音乐采样按乐器或功能归类，默认不推测材质。
- **技术检查**读取整个文件。任意声道连续 3 个采样点达到绝对值 0.9999 或幅度超过 1，提示疑似削波。峰值小于 −75 dBFS 提示接近静音，小于 −40 dBFS 提示电平低。超过 1 秒且活动帧少于 0.5% 提示静音段长。低于 32 kHz 提示低采样率。检测没有涵盖底噪、相位、真峰值、混音适配性或主观审美。
- **找相似**用本地 CLAP 向量计算余弦相似度，仅在已分析、有声音向量的当前筛选范围内排序。结果少时先放宽筛选。按 Ctrl+L 查找，Esc 退出。
- **我的偏好**只用有向量的素材。4–5 星的平均向量减去一半的 1–2 星平均向量，3 星和未评星不参与。改变评分后重新选一次排序即可更新。建议在常用类别里分别挑一些喜欢与不喜欢的样例，再听排序靠前的结果。鼓、环境和拟音等偏好目前共用一份向量，可先按类别筛选。偏好排序没有训练或上传你的录音。
- 试跑的类别比较、限制与速度见 [本机实验记录](PILOT.md)。

## 扩展到更多硬盘

左下角“添加目录”选择游戏音效或音乐采样，并指定哪一级目录代表素材包。两个初始目录根据其实际嵌套结构作了分组，其他目录由添加时的选择决定。同一根目录下同名包会合并显示。索引按路径计数，不做内容去重。仅扫描普通目录，跳过目录联接、符号链接、压缩包、插件预设和 MIDI。音频主要覆盖 WAV、FLAC、AIFF、OGG 和 MP3，部分容器取决于 libsndfile 解码支持。

添加文件或更换文件后，选择“管理 → 增量刷新所有目录”。文件大小、修改时间或库类型改变会触发重新分析标记。离线根目录会跳过，重新接盘后再刷新。文件重命名后视为新路径。已移出文件在下次成功刷新后隐藏。移出索引会同时清除该根目录的评分、标签和向量。

通过“管理 → 打开索引和片段目录”可查看 `%LOCALAPPDATA%\SoundShelf`。请在关闭客户端后备份整个目录，尤其是 `catalog.db` 和 `Clips`。DAW 工程可能直接引用原件或这里的片段，归档工程时要收集媒体，避免随手清空 Clips。GUI 当前用 CPU 和 SQLite，建议按磁盘和素材包分批分析。数百万条规模的 UI 搜索、排序和连续运行尚未压测。

## 模型与标签文件说明

- **`models/labels.npz` 与 `models/clap2-labels/*.npz`（约 0.6 MB，已随仓库提交）**：这些不是模型权重，而是提前用文本编码器算好的**固定分类/材质提示词向量库**（材质、游戏音效分类、音乐采样分类）。软件运行时只依赖音频编码器和这些向量库，无需加载庞大的文本编码器。
- **内置 CLAP 音频编码器 `models/clap_audio.onnx`（约 78 MB，未提交到 Git）**：Windows Release 压缩包内已集成该文件与上述标签库，解压即可直接离线使用；若从源码构建，请从 [DeafBoyAudio/audio-compass-models](https://huggingface.co/DeafBoyAudio/audio-compass-models) 下载 `clap_audio.onnx` 放到 `models/` 目录（若需用 `build_labels.py` 重新生成 `labels.npz`，再额外下载 `clap_text.onnx`、`clap_vocab.json` 与 `clap_merges.txt`）。
- **可选 CLAP2 模型（XXS / XS / S / M / L）**：未打入安装包和 Git 仓库，可在软件内「分析中心 → 模型管理」直接从 Hugging Face（`laion/clap2-*-audioxl-s1B`）按需下载（支持暂停/续传与 SHA-256 校验），或关联本机已有模型目录，并连接已安装 PyTorch 与 OpenCLIP 的 Python 环境。

## 本地构建与复验

开发环境为 Python 3.11、PySide6、SQLite、ONNX Runtime、SoundFile、SoundDevice、soxr。工作区已有虚拟环境、模型及标签向量。运行 `.venv\Scripts\python.exe -X utf8 test_app.py` 可用独立临时库测试。执行 `.\build.ps1` 构建本地客户端，构建会替换 dist 中之前的程序，先关闭应用。

参考 [LAION CLAP](https://github.com/LAION-AI/CLAP)、[本地 ONNX 权重与许可说明](https://huggingface.co/DeafBoyAudio/audio-compass-models)、[UCS 分类](https://universalcategorysystem.com/) 和 [FL Studio 外部拖放说明](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/playlist_audioclip.htm)。模型文件对照上游 SHA256SUMS 验证。运行时只用音频编码器和预计算的英文标签向量。开发时如需改标签，在 build_labels.py 中修改提示词并重新运行，随后重新构建。

