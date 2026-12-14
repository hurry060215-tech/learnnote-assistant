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

## 阶跃星辰 Step Plan

请使用 **LearnNote 0.2.24 或更高版本**。若设置中看不到 Step Plan，请先升级客户端。0.2.23 的连接测试会拒绝这个套餐地址。

1. 在工作台打开 **设置 → AI 模型**，选择 **阶跃星辰 Step Plan**。已有自定义 OpenAI 兼容连接也可以继续使用同一地址。
2. 服务地址填 `https://api.stepfun.com/step_plan/v1`，模型 ID 填 `step-3.7-flash`。LearnNote 会追加 `/chat/completions`。填写自己的 Step API Key，然后点击 **测试连接**。这会使用套餐额度发送一次短对话。
3. 文字测试通过后选择 **保存模型连接**。后续任务通过本机服务使用这组连接。需要画面笔记时，可点 **测试图片识别**，它仅发送程序生成的红蓝测试图。

如果同步模型列表时提示接口不可用，保留手填的模型 ID，直接测试文字连接。只填了 `step` 时，点 **改用 step-3.7-flash** 即可补全。这个按钮只改型号，点 **测试连接** 才会发出测试请求。鉴权失败时，核对 Key 所属账号及其套餐权限；额度或限流错误可在供应商控制台核对。请勿将 Key 放入服务地址、笔记或诊断截图。[阶跃星辰官方套餐接口与型号](https://platform.stepfun.com/docs/zh/step-plan/integrations/reasoning-api)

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
