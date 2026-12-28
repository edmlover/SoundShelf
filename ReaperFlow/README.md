# ReaperFlow 0.1 · REAPER 工作流预演

[打开编辑器](index.html) · [界面预览](preview.png) · [默认预演动作](ReaperFlow_Preview.lua) · [开发计划](PLAN.md)

这是独立的本地项目。双击 index.html 用浏览器打开，运行时无需服务器、编译或安装 npm 依赖。当前只提供一条四步线性流程，适合先校对筛选规则、区域范围与命名。不会主动连接 DAW。

## 先试一遍

1. 默认示例 5 条，最短时长 80 ms，忽略静音，输出 3 条。将最短时长改为 1000 ms，输出应变成 1 条。
2. 点击左侧的「读取选中条目」或结果区的「切换数据源」，导入 SoundShelf 3.1 素材归档的 manifest.json。预演按清单里每个唯一原件的时长接排。来源未知或时长缺失会跳过。页面最多展示 300 行结果。
3. 设置 Take 名称包含的文本、最短时长和条目静音过滤。关键词区分大小写。填写区域前后延长量，起点最低是 0 秒。编号按开始位置递增，同一起点保留选择枚举顺序。
4. 设置前缀、起始编号、是否包含 Take 名称。点击「保存 JSON」，下次用「打开流程」恢复。流程文件只保存参数，无音频或工程路径。刷新页面前先保存。
5. 点击「导出预演 Lua」。在 REAPER 的 Actions → Show action list → Main → New action → Load ReaScript 中加载下载的 Lua。选中条目并运行，控制台显示区域起止秒数和拟用名称。默认版也可用本目录的 ReaperFlow_Preview.lua。

**数据源区别**　网页用示例或归档清单，Lua 在运行时读取真实选中的媒体条目，使用实际位置和长度。两边共享参数。归档没有 DAW 时间轴、重复编排、轨道静音或路由，因此网页结果不能还原工程。Lua 的静音选项仅判断条目，未纳入父轨、包络、独奏和总线路由。

**安全边界**　0.1 不创建区域、不重命名条目、不调用第三方动作、不写工程。配置导入仅接受固定字段，使用只读模板生成脚本。导入 JSON 不执行其中的任意代码。运行前可检查导出的 Lua。接口依据 [REAPER 官方 ReaScript 参考](https://www.reaper.fm/sdk/reascript/reascripthelp.html)。

## 验证

- 在项目目录用 node test.cjs 核对命名、筛选、归档及无效输入，并重新生成默认 Lua。
- 在 SoundDesign 根目录用 node desktop/node_modules/electron/cli.js ReaperFlow/ui-test.cjs 跑独立页面的界面测试。
- 在 SoundDesign 根目录用 .venv/Scripts/python.exe ReaperFlow/test_lua.py 调用开发用的 build/qa-lua 运行时，交叉验证三组 JavaScript 和 Lua 输出。
- 三组检查均通过。Lua 使用模拟宿主，未在你的实际工程中运行。
