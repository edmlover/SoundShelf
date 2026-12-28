# SoundShelf Studio

面向游戏音效设计与音乐制作的 Windows 本地素材浏览器。在资料库里用中文或参考声音找素材，切到窄窗试听，再把原件、选区或分层混音拖进 REAPER 和 FL Studio。

**[下载 Windows x64 便携包](https://github.com/edmlover/SoundShelf/releases/download/v0.9.0/SoundShelf-Studio-0.9.0-Windows-x64.zip)**　·　[使用手册](STUDIO.md)　·　[DAW 工作流](DAW_WORKFLOW.md)　·　[更新记录](CHANGELOG.md)

> **v0.9.0 公开测试版** 发布于历史标签 v1.0.0 之后。项目仍在测试期，后续按 0.x 递增。请从 [最新 Release](https://github.com/edmlover/SoundShelf/releases/latest) 手动下载更新。

![资料库中的节奏、调性、采样类型与波形](desktop/musicLibrary.png)

## 从一个素材包开始

1. 将 ZIP 完整解压到新目录，运行 `SoundShelf Studio.exe`。内置 CLAP 可在本机离线运行，无需单独安装 Python 或配置 API 密钥。
2. 在「素材库管理 → 添加目录」选择一个素材包。制作模式能直接展开文件夹试听。刷新目录索引后，可在资料库跨目录搜索。
3. 用 `Ctrl+F` 搜索文件名和标签，方向键选中，空格试听。试试选中几条声音运行「分析所选」，再打开「智能搜索」找相近的声音。
4. 按 `Tab` 切换模式。默认用 `Ctrl+Alt+F` 从 DAW 唤出快速搜索。拖动列表行发送原件，划选波形后拖橙色按钮发送选区。
5. 按 `Ctrl+B` 收进工程篮，`Ctrl+Shift+B` 打开篮子。可预听多层组合，再导出混音或起点对齐的独立文件。

<details>
<summary>查看制作模式窄窗</summary>

![制作模式](desktop/musicTree.png)

</details>

## 升级与数据

退出旧版和托盘进程，备份 `%LOCALAPPDATA%\SoundShelf`，保留素材原件和 DAW 工程。新版默认沿用本机索引。请勿让两个版本同时写入同一个库。更新快捷方式，若已注册 REAPER 动作，请核对它指向新版的 `resources/app/SoundShelf_REAPER.lua`。在「工作流设置」标题查看当前版本。

- 目录迁移可预览、备份并重连。保持相对路径和文件内容有助于复用分析结果。索引备份不含原件和已导出的片段。
- 可选的五档 CLAP2 可在「分析中心 → 模型管理」下载或关联本机权重，需要另配兼容的 Python 推理环境。首次下载需要联网。
- 技术检查、材质判断与音乐识别均可能误判。个人反馈与工程使用学习分开控制，行为采集和工程同步默认关闭。
- REAPER 通过 Lua 动作读取工程快照。FL Studio 核对导出的媒体文件夹，无法直接解析 FLP。素材归档只涵盖已核验的音频及清单，完整工程请另行保存。

## 进一步了解

[独立的 ReaperFlow 预演工具](ReaperFlow/README.md) · [本地构建和发布](DEVELOPMENT.md) · [路线图](ROADMAP.md) · [ISC 许可](LICENSE) · [第三方组件](THIRD_PARTY.md)
