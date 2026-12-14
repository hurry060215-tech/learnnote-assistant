# LearnNote

把一堂课读成一份可以回看的笔记。LearnNote 把整理出的重点、带时间的字幕和你的补充放在一起，笔记保存在你的电脑上。

[下载 Windows 版](https://github.com/hurry060215-tech/learnnote-assistant/releases/download/v0.2.23/LearnNote-Setup-x64.exe) · [看一篇示例笔记](https://hurry060215-tech.github.io/learnnote-assistant/#workspace) · [使用帮助](SUPPORT.md)

## 从一句话开始

同一天下午两点，无遮阴处的路面是 42°C，树荫下是 34°C。能据此说“树荫让气温降低了 8°C”吗？[比较路面与空气](https://hurry060215-tech.github.io/learnnote-assistant/#plate-title)，再听 [01:05 的示例原话](https://hurry060215-tech.github.io/learnnote-assistant/#cue-air)，写下你的判断。

下图来自 v0.2.24 工作台。内置课程使用虚构街区的教学数据，下载入口以当前公开版本为准。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="site/assets/microclimate-reader-dark.png">
  <img alt="LearnNote 工作台显示街区测温笔记，00:44、01:05 和 01:48 可回到对应原课。" src="site/assets/microclimate-reader-light.png">
</picture>

## 在电脑上使用

| 入口 | 适用场景 |
| --- | --- |
| Windows 10 / 11 x64 | 请下载上方安装包，选择 D 盘等非系统盘安装，再启动 LearnNote。 |
| macOS | [下载完整源码 ZIP](https://github.com/hurry060215-tech/learnnote-assistant/archive/refs/tags/v0.2.23.zip)，解压后运行 `start-learnnote.command`。需要可用的 `python3`，首次启动联网准备依赖。 |
| Chrome / Edge 扩展 | 需要使用已登录页面中的字幕或视频时，[下载扩展 ZIP](https://github.com/hurry060215-tech/learnnote-assistant/releases/download/v0.2.23/LearnNote-Browser-Extension-v0.2.23.zip)，解压后加载包含 `manifest.json` 的文件夹。[安装与连接说明](docs/EXTENSION_CONNECTION.md) |

## 做出第一篇笔记

1. **选材料。** 粘贴视频链接，或拖入本地视频、PDF、Markdown 或文本。使用扩展时，先核对视频、分 P 和站点，再交给本机工作台。
2. **选处理方式。** 有字幕时可以直接保留原文。生成总结需要文字模型；需要理解板书或演示时，选择图文笔记。选用远程服务时，所需材料会发送给该服务商。
3. **核对并补充。** 点击时间回看来源，在「我的补充」写下自己的理解；需要分享时可导出 Word、PDF 或 HTML。总结失败时，已取得的字幕可用于重试。

[模型配置](SUPPORT.md) · [支持的来源](docs/SOURCE_COMPATIBILITY_MATRIX.md) · [隐私与数据使用](PRIVACY.md) · [Obsidian 集成](integrations/obsidian-learnnote/README.md)

在开发版中，点击首页的示例笔记就能跟着三分钟课程试读。按 **Ctrl + K**（macOS 用 **⌘ + K**）打开[学习技能库](docs/GLOBAL_ASSISTANT.md)，选择原文自测，或把常用提问保存为可复用的技能。你还可以在「设置 → AI 模型」里直接选择[阶跃星辰 Step Plan](SUPPORT.md#阶跃星辰-step-plan)。

## 开发与反馈

[贡献指南](CONTRIBUTING.md) · [项目架构](docs/ARCHITECTURE.md) · [发布流程](docs/RELEASING.md) · [历史版本](https://github.com/hurry060215-tech/learnnote-assistant/releases)

[提交使用问题](https://github.com/hurry060215-tech/learnnote-assistant/issues)时，请描述输入类型、操作步骤、预期和实际结果。涉及凭据或私人资料的问题请通过[安全报告渠道](SECURITY.md)反馈。
