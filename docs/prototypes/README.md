# LearnNote 早期交互研究

以下两个对照样本保留用于历史复测。当前只维护一套[实际学习工作台](../../web/index.html)，需随本机服务启动。[使用说明](../../README.md)

用浏览器打开 [原型对比](index.html)。四个入口分别为官网首页、工作台、扩展侧栏和阅读页。选择 [阅读手册](handbook.html#reader) 可在正文旁展开出处；选择 [课程工作桌](workbench.html#reader) 可并排查看资料与正文。

## 试用

1. 打开扩展侧栏，把示例课程交接到工作台。
2. 选择「添加资料」，加入午后温度观测表和旧笔记。选择「整理笔记」，勾选本次要用的资料。
3. 在阅读页打开 PDF 引用，核对路面及空气温度的差值。写下自己的补充，保存后刷新页面，检查保存结果。
4. 返回工作台，选择「继续阅读」回到上次核对的段落。可用「切换明暗」和「字号」比较阅读效果。

三份资料都是为这组原型制作的合成示例。点击来源可以打开实际文件。

- [测温时，先看测的是什么（MP4，3 分 01 秒）](../../web/samples/microclimate.mp4#t=134,162)。短片含中文语音和画面字幕，所引原话位于 02:14–02:42。[逐段字幕（VTT）](../../web/samples/microclimate.vtt)
- [街区午后温度观测表（PDF）](samples/observations.pdf#page=2)。共 3 页，第 2 页表 1 列出路面和空气的四个读数。
- [上次测温时漏记了什么（Markdown）](samples/field-notes.md)。[可在浏览器定位第 3 段](samples/field-notes.html#entry-3)。

各方案独立保存在当前浏览器，浏览器禁止本地文件存储时会提示。整套目录可离线打开，整理使用示例段落，不需启动 LearnNote 或配置模型。

已有仓库 Playwright 依赖和 Edge 时，可运行 `node docs/prototypes/verify.cjs`。脚本使用独立临时浏览器上下文核验四个入口及上述流程，更新 `previews/` 对比图，并将桌面与窄屏截图写入 `build/prototype-acceptance/`。
