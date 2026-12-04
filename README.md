# LearnNote

看过的内容，变成自己的笔记。把视频和学习资料整理成笔记，点回原话，写下自己的理解。笔记保存在你的电脑上。

[下载 Windows 版](https://github.com/hurry060215-tech/learnnote-assistant/releases/download/v0.2.23/LearnNote-Setup-x64.exe) · [看一篇示例笔记](https://hurry060215-tech.github.io/learnnote-assistant/#workspace)

![LearnNote 工作台中的梯度下降示例笔记](site/assets/learnnote-gradient-reader.png)

## 看一篇笔记

打开[示例笔记 · 理解梯度下降](https://hurry060215-tech.github.io/learnnote-assistant/#workspace)，从一个重点跳到对应字幕，再回到正文。自己的笔记也可以这样读：核对老师的原话，把仍然不懂的问题交给助手，或把想通的地方写进「我的补充」。

## 安装

| 使用方式 | 下载与打开 |
| --- | --- |
| Windows 10 / 11 x64 | 下载上方安装包，完成安装后打开 LearnNote。 |
| macOS | [下载完整源码 ZIP](https://github.com/hurry060215-tech/learnnote-assistant/archive/refs/tags/v0.2.23.zip)，解压后运行项目中的 `start-learnnote.command`。需要可用的 `python3`，首次启动联网准备依赖。 |
| 交接已登录的视频页面 | [下载浏览器扩展](https://github.com/hurry060215-tech/learnnote-assistant/releases/download/v0.2.23/LearnNote-Browser-Extension-v0.2.23.zip)，解压后在 Chrome 或 Edge 扩展管理页加载包含 `manifest.json` 的文件夹。[图文与连接说明](docs/EXTENSION_CONNECTION.md) |

## 做出第一篇笔记

1. 打开工作台，粘贴视频链接，或选择本地视频、PDF、Markdown、TXT、HTML 文件。需要使用当前页面登录状态时，打开浏览器扩展，核对视频和分 P，再发送到工作台。
2. 有字幕的视频可以直接保存字幕原文。要整理成总结，先在设置中连接文字模型。选择远程服务时，所选学习材料会发送给该服务；需要理解板书或演示时，再选择图文笔记。
3. 打开生成的笔记，点时间位置回到来源，在「我的补充」写下自己的理解。总结失败时，已取得的字幕会保留，可以重试整理。

[模型配置和使用帮助](SUPPORT.md) · [支持的来源](docs/SOURCE_COMPATIBILITY_MATRIX.md) · [数据使用说明](PRIVACY.md) · [Obsidian 同步](integrations/obsidian-learnnote/README.md)

## 开发与反馈

[开发环境、构建与测试](CONTRIBUTING.md) · [项目架构](docs/ARCHITECTURE.md) · [发布流程](docs/RELEASING.md) · [历史版本](https://github.com/hurry060215-tech/learnnote-assistant/releases)

[提交使用问题](https://github.com/hurry060215-tech/learnnote-assistant/issues)时，请描述输入类型、操作步骤、预期和实际结果。涉及凭据或私人资料的问题请通过[安全报告渠道](SECURITY.md)反馈。
