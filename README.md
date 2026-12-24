# LearnNote

把一堂课读成一份可以回看的笔记。LearnNote 把整理出的重点、带时间的字幕和你的补充放在一起，笔记保存在你的电脑上。

[下载 Windows 版](https://github.com/hurry060215-tech/learnnote-assistant/releases/download/v0.2.26/LearnNote-Setup-x64.exe) · [看一篇示例笔记](https://hurry060215-tech.github.io/learnnote-assistant/#workspace) · [使用帮助](SUPPORT.md)

## 从一句话开始

同一天下午两点，无遮阴处的路面是 42°C，树荫下是 34°C。能据此说“树荫让气温降低了 8°C”吗？[比较路面与空气](https://hurry060215-tech.github.io/learnnote-assistant/#plate-title)，再听 [01:05 的示例原话](https://hurry060215-tech.github.io/learnnote-assistant/#cue-air)，写下你的判断。

在网页的「我的补充」里写下判断，点「放入本页示例」，就能把笔记和两处原话链接一起下载。打开电脑上的 LearnNote 也能试读这堂示例课，无需配置模型。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="site/assets/microclimate-reader-dark.png">
  <img alt="LearnNote 工作台显示街区测温笔记，00:44、01:05 和 01:48 可回到对应原课。" src="site/assets/microclimate-reader-light.png">
</picture>

## 在电脑上使用

| 入口 | 适用场景 |
| --- | --- |
| Windows 10 / 11 x64 | 下载上方安装包，选择 D 盘等非系统盘安装，从开始菜单打开 LearnNote。安装包未签名，Windows 可能显示“未知发布者”。[查看 SHA-256 校验值](https://github.com/hurry060215-tech/learnnote-assistant/releases/download/v0.2.26/SHA256SUMS.txt) |
| macOS | [下载完整源码 ZIP](https://github.com/hurry060215-tech/learnnote-assistant/archive/refs/tags/v0.2.26.zip)，解压后运行 `start-learnnote.command`。推荐 Python 3.12。首次启动联网准备依赖，使用时请保持终端打开。 |
| Chrome / Edge 扩展 | 需要使用已登录页面中的字幕或视频时，[下载扩展 ZIP](https://github.com/hurry060215-tech/learnnote-assistant/releases/download/v0.2.26/LearnNote-Browser-Extension-v0.2.26.zip)，解压后在浏览器扩展管理页加载含 `manifest.json` 的文件夹。在工作台「设置 → 存储与连接」生成配对码，2 分钟内填到扩展侧栏。升级时请同时更新两端并重新配对。[安装与连接说明](docs/EXTENSION_CONNECTION.md) |

使用 Obsidian 时，请把[桌面插件](integrations/obsidian-learnnote/README.md)也更新到 0.1.1。升级只需替换三个插件文件，原有设置和个人笔记可以保留。

## 做出第一篇笔记

1. **选材料。** 粘贴视频链接、文字或 Markdown，也可以拖入视频、PDF 和文本文件。使用扩展时，先核对视频、分 P 和站点，再交给本机工作台。
2. **选处理方式。** 有字幕时可以直接保留原文。生成总结需要文字模型。需要理解板书或演示时，选择图文笔记。选用远程服务时，所需材料会发送给该服务商。
3. **核对并补充。** 点时间回看来源，按 **Ctrl / ⌘ + F** 查找正文。找到相关段落后，还要对照原话确认它能否支持这句话。选中一句就能写补充，保存后能从补充找到原句。
4. **带走笔记。** 在「更多操作 → 导出」中选择已保存的修订稿或原始正文，决定是否包含个人补充，再导出 Word、PDF、HTML 或 Markdown。

[模型配置](SUPPORT.md) · [支持的来源](docs/SOURCE_COMPATIBILITY_MATRIX.md) · [隐私与数据使用](PRIVACY.md)

按 **Ctrl + K**（macOS 用 **⌘ + K**）打开[学习技能库](docs/GLOBAL_ASSISTANT.md)，选择原文自测，或把常用提问保存为可复用的技能。你还可以在「设置 → AI 模型」里直接选择[阶跃星辰 Step Plan](SUPPORT.md#阶跃星辰-step-plan)。

## 开发与反馈

[本版体验与验收](https://github.com/hurry060215-tech/learnnote-assistant/blob/main/docs/qa/20261224-release-026.md) · [上一版阅读计时样本](docs/qa/20261219-release-025.md) · [贡献指南](CONTRIBUTING.md) · [项目架构](docs/ARCHITECTURE.md) · [发布流程](docs/RELEASING.md) · [历史版本](https://github.com/hurry060215-tech/learnnote-assistant/releases)

[提交使用问题](https://github.com/hurry060215-tech/learnnote-assistant/issues)时，请描述输入类型、操作步骤、预期和实际结果。涉及凭据或私人资料的问题请通过[安全报告渠道](SECURITY.md)反馈。
