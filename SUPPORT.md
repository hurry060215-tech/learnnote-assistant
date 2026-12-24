# LearnNote Support

## Where to ask

Use a GitHub issue for reproducible product problems and feature proposals:

- **Bug report**: client, extension, export, transcription, visual slicing, or
  note behavior.
- **Media/site compatibility**: a public or redacted page that LearnNote cannot
  detect or download.
- **Feature request**: a concrete learning workflow that fits LearnNote's
  local-first boundaries.

For a possible vulnerability, credential leak, unauthorized data access, or
privacy failure, do not open a detailed public issue. Follow
[SECURITY.md](SECURITY.md).

Community support is best effort. There is no guaranteed response time or
private one-to-one support channel.

## Windows 安装

请选择 D 盘或其他非系统盘安装 LearnNote。升级时先退出正在运行的客户端，再运行新版安装包并保留原资料目录。客户端安装目录与资料目录都需要位于非系统盘。

## 更新后连接浏览器

从 0.2.25 或更早版本升级时，请同时更新工作台和扩展。在 Chrome 或 Edge 扩展管理页重新加载扩展，并刷新视频页。普通链接和本地文件仍可直接使用。

在扩展点 **打开配对页**，核对工作台地址。在 **设置 → 存储与连接** 点 **生成配对码**，两分钟内把 8 位数字输入扩展。每个浏览器配置分别授权，断开连接不会删除已保存的笔记。[配对与撤销](docs/BROWSER_PAIRING.md) · [视频片段与扩展安装](docs/EXTENSION_CONNECTION.md)

## Obsidian 无法读取笔记

使用 LearnNote 0.2.26 时，请同时更新 Obsidian 桌面插件至 0.1.1。插件使用本机连接，无需填写浏览器配对码。按[安装说明](https://github.com/hurry060215-tech/learnnote-assistant/tree/main/integrations/obsidian-learnnote)替换三个插件文件，保留设置和个人内容。

## 从粘贴的文字开始

点首页的 **粘贴文字**，填入原文。标题留空时使用第一行。点 **保存并阅读** 后，这份 Markdown 资料会出现在资料库。关闭输入框会在当前窗口保留未保存的文字，退出或刷新窗口前请先保存。相同原文会打开已有资料，保留个人修订和补充。点 **来源** 可核对最初保存的内容。

若正文或补充列表加载失败，点相应的重新读取按钮。保存时断线，编辑框会保留输入。重新连接后可再次保存。另一窗口已经改动过正文时，先复制这次编辑内容，核对最新版本后再决定怎样合并。

| 阅读时的操作 | 快捷键 |
| --- | --- |
| 查找当前笔记 | Ctrl / ⌘ + F |
| 跨资料搜索原文和字幕 | Ctrl / ⌘ + Shift + F |
| 上一处、下一处 | Shift + Enter、Enter |
| 保存正文修改 | Ctrl / ⌘ + S |
| 保存补充或粘贴的文字 | Ctrl / ⌘ + Enter |
| 打开学习技能库 | Ctrl / ⌘ + K |

## 找到一句原话

记得标题时用左侧的标题搜索。只记得一句话时，点 **搜原文和字幕**，可以分别搜索文档、视频字幕或两者。选择命中的原句会打开对应来源，点 **返回搜索** 可回到刚才的结果。查询不调用模型，不把个人修订、批注、社区观点或生成摘要当作原话。

读到需要核对的表述时，展开 **来源核对**。逐字匹配只说明材料中有对应原句。章节主题、时间点或相似词只提供回看位置。跨语言总结、改写和自动转写的错字都可能让原句无法直接匹配。旧笔记中的「未找到支持来源」不说明下载失败，也不要求购买课程或安装扩展。请先听原句或看画面，再决定是否修改。

旧版创建的长课只搜得到开头时，可以从存储设置重建任务索引。先备份资料库，完成后再查靠近末尾的关键词。

## 回收临时空间

打开已完成的视频，点 **查看处理记录 → 检查临时文件**。工作台按实际文件显示可释放的空间。可以取消，也可以在核对后确认。运行或重试中的任务不能清理。下载的原件、播放视频、字幕、笔记和个人批注会保留。

## 导出修订稿

打开笔记的 **更多操作 → 导出**。若已保存过正文修改，默认导出「我的修订」。需要最初的版本时选择「原始正文」。个人补充可以单独取消勾选。支持 HTML、Word、PDF 和 Markdown，字体、间距和页边距放在「排版与预设」中。

导出只使用已经保存的内容。若另一窗口修改了这份笔记，重新打开并核对最新修订后再导出。排版预设不保存笔记的修订编号。

导出 HTML 后，离线网页会随屏幕宽度和深浅主题调整。字号、页边距和方向等打印设置仍然有效。修改勾选内容后要重新预览，之前的下载回复不会带回已经取消的批注。

## 阶跃星辰 Step Plan

请使用 **LearnNote 0.2.24 或更高版本**。若设置中看不到 Step Plan，请先升级客户端。0.2.23 的连接测试会拒绝这个套餐地址。

1. 在工作台打开 **设置 → AI 模型**，选择 **阶跃星辰 Step Plan**。已有自定义 OpenAI 兼容连接也可以继续使用同一地址。
2. 服务地址填 `https://api.stepfun.com/step_plan/v1`，模型 ID 填 `step-3.7-flash`。LearnNote 会追加 `/chat/completions`。填写自己的 Step API Key，然后点击 **测试连接**。这会使用套餐额度发送一次短对话。
3. 文字测试通过后选择 **保存模型连接**。后续任务通过本机服务使用这组连接。需要画面笔记时，可点 **测试图片识别**，它仅发送程序生成的红蓝测试图。

如果同步模型列表时提示接口不可用，保留手填的模型 ID，直接测试文字连接。只填了 `step` 时，点 **改用 step-3.7-flash** 即可补全。这个按钮只改型号，点 **测试连接** 才会发出测试请求。鉴权失败时，核对 Key 所属账号及其套餐权限；额度或限流错误可在供应商控制台核对。请勿将 Key 放入服务地址、笔记或诊断截图。[阶跃星辰官方套餐接口与型号](https://platform.stepfun.com/docs/zh/step-plan/integrations/reasoning-api)

## 更换模型或更新客户端

修改服务地址时，工作台会清除尚未保存的密钥。请核对新的服务商后再填写。OpenRouter 已授权账号和手动输入的 Key 可以分别保存，选择已连接账号时使用该账号。

在 **设置 → 更新中心** 分别查看客户端和浏览器扩展。上次下载的文件被移动或校验失败时，可以重新下载。断网时请以当前安装版本为准，恢复联网后点 **立即检查**。

## Before filing

1. Update the desktop client and browser extension to the same latest version.
2. Confirm the client is running and the extension reports that the local
   service is connected.
3. For a current-page task, refresh the page, play the intended video for
   several seconds, then run detection again.
4. Try a local video to distinguish a page-detection problem from a
   transcription or model problem.
5. Export a redacted diagnostic report when the client provides one.

## Safe diagnostic information

Useful:

- LearnNote and extension versions;
- Windows, Chrome, or Edge version;
- task phase and structured error code;
- whether the source was local, direct URL, MP4, HLS, DASH, or `blob:`/MSE;
- whether local or remote transcription and text or vision summarization were
  selected;
- redacted logs, screenshots, and a minimal public test page.

Never post:

- API keys, cookies, authorization headers, browser profiles, or credentials;
- private or signed media URLs and URL query tokens;
- personal data or unredacted course/account information;
- copyrighted videos, paid course files, or complete task directories you are
  not allowed to redistribute.

## Previewing a task diagnostic report

The current source implementation opens a local preview from the task's
Diagnostics or Support package action. Choose Markdown or JSON, inspect the
complete report, then explicitly save that same preview. Changing format fetches
a new snapshot; saving does not fetch it again. Nothing is automatically uploaded
or sent to an issue tracker. These changes do not replace existing release assets.

The report keeps known categories and bounded numbers: recorded stage durations,
configured transcription versus observed subtitle source, model outcomes, source
check issue codes and repair outcomes, and whether saved subtitles can support a
summary retry. It excludes titles, task identifiers, URLs, endpoints, paths,
credentials, raw errors, prompts, subtitles and note bodies. The compatibility
support ZIP uses the same boundary for all four members.

Read unknown values literally. Current app version is not the historical task-run
version; an old task may not have a recorded run version or build revision. Stage
durations are per recorded attempt and may overlap; do not add them into a total.
Task-linked model request totals, token use and cost are unknown when no linked
ledger exists. A source-check rejection is an automated check result, not semantic
verification or a determination that the subtitles are accurate.

Exporting diagnostics does not rerun transcription or summarization and does not
rewrite the old task. When reporting a failed long input, inspect this report
first rather than repeating the entire processing job. A saved-transcript retry
may avoid download/transcription, but its mode, media requirements and model
readiness still apply.

Ordinary note, transcript, document and study-bundle exports intentionally contain
learning content. A content-free diagnostic section does not make those complete
exports anonymous. Review screenshots and any additional files separately before
choosing to share them.

## Product boundaries

LearnNote attempts to reuse media resources that the current authorized browser
session can access, or processes a local file supplied by the user. It does not
record the browser tab, bypass DRM or access controls, grant download rights,
complete lessons, or fabricate learning progress.

When a site exposes only protected or non-reusable playback data, the supported
fallback is a user-authorized local video or page-text note. Compatibility with
a site can change when its player or authorization flow changes.

## Deployment boundary

The desktop backend listens on `127.0.0.1` by default. A Docker or server
deployment is an operator-managed mode and requires authentication, HTTPS,
network controls, backups, and a deliberate data-retention policy. Do not
expose the raw LearnNote API to the public internet.
