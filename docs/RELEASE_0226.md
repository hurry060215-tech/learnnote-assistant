# LearnNote v0.2.26

搜到一句话，可以回到它所在的段落或视频。翻译与改写的核对状态集中在「来源核对」里，阅读时不再反复打断正文。

## 如果你在用 Obsidian

请将桌面插件更新到 0.1.1。下载本页的 Source code (zip)，按[安装说明](https://github.com/hurry060215-tech/learnnote-assistant/tree/v0.2.26/integrations/obsidian-learnnote)复制三个插件文件。保留已有设置、笔记和个人补充。

## 如果你在用浏览器扩展

**请同时更新客户端和扩展。** 先退出旧版并安装新客户端。把新扩展 ZIP 解压到原扩展文件夹，在 Chrome 或 Edge 的扩展管理页点「重新加载」，再刷新视频页。

1. 打开侧栏的「打开配对页」，或在工作台进入「设置 → 存储与连接」。
2. 核对工作台地址，点「生成配对码」。两分钟内把 8 位码填回 LearnNote 扩展。
3. 确认视频标题、分 P 和站点权限。选片段可以输入 `01:05`，也可以用当前播放位置设置起点或终点。

若旧侧栏提示工作台未启动，请先确认扩展已经更新并重新加载。只使用链接或本地文件时无需配对。[安装与连接](https://github.com/hurry060215-tech/learnnote-assistant/blob/v0.2.26/docs/EXTENSION_CONNECTION.md) · [管理和撤销配对](https://github.com/hurry060215-tech/learnnote-assistant/blob/v0.2.26/docs/BROWSER_PAIRING.md)

## 读课、查找和问答

- 按 **Ctrl / ⌘ + Shift + F** 搜索已导入的文档原文和视频字幕。结果带有命中片段，可以回看来源，再回到搜索结果。**Ctrl / ⌘ + F** 仍在当前笔记里查找。
- 生成笔记时保留引号和括号内的完整问句。章节时间和与原文同名的主题可帮助回看，候选位置仍需核对。转写中的局部措辞差异会结合上下文判断，避免不必要的整篇重写。
- 助手可以在本机解释来源状态、生成步骤和扩展配对。询问整篇资料时优先展示目录和跨章节摘录。长回答从开头显示。
- 长课的逐句索引覆盖结尾。多段资料的正文与出处一起写入资料库。读取旧资料不会自动改写个人修订或批注。

## 导出和空间

- HTML 导出会适应手机、深色及放大阅读，宽表和代码可单独滚动。预览里点击目录仍留在笔记中，打印使用选定字号和页边距。
- 打开已完成视频的「查看处理记录 → 检查临时文件」，核对清单和预计空间后再选择是否释放。下载原件、原始转写、视频和个人笔记均保留。
- PDF 渲染改用独立进程中的 PDFium。Windows 的 FFmpeg、FFprobe 和 PyAV 共用一套动态库。应用随附对应源码、许可证、构建脚本和校验清单。

## 安装和校验

Windows 10 / 11 x64 用户下载 **LearnNote-Setup-x64.exe**，选择 D 盘等非系统盘。升级时保留原资料目录，建议先备份。便携版请完整解压后打开 **LearnNote.exe**。安装包没有 Windows 发布者签名，系统可能显示“未知发布者”，请核对 **SHA256SUMS.txt**。macOS 仍可从完整源码运行。

[使用帮助](https://github.com/hurry060215-tech/learnnote-assistant/blob/v0.2.26/SUPPORT.md) · [开源组件说明](https://github.com/hurry060215-tech/learnnote-assistant/blob/v0.2.26/THIRD_PARTY_NOTICES.md)
