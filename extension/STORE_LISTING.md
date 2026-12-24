# LearnNote Browser Extension Store Listing

## Product name

LearnNote Current Video Assistant

## Short description

Send a video or selected clip from Chrome or Edge to your local LearnNote workspace and revisit the source.

## Detailed description

Pair this browser with your local LearnNote workspace. Open a video you have permission to use. Check the title, episode and available subtitles, then choose a learning task.

- Save existing captions and timestamps without configuring a model.
- Send a whole video or mark a clip using the player position, seconds or timestamps.
- Search the transcript and click an original line to return to the video.
- Use a text or vision model configured in the local client to organize notes.

Video retrieval, transcription and note processing run in the local client or use services explicitly selected by the learner. The extension does not record tabs, bypass DRM, access restrictions or paywalls, or alter course progress.

## Single purpose

Identify the current video and hand the learner’s selected material to the paired local workspace for a source-linked note.

## Category

Productivity

## Language

- Primary: Simplified Chinese
- Secondary: English (runtime strings and manifest metadata)

The extension includes Chrome locale resources in _locales/zh_CN and
_locales/en. Product UI follows the browser display language. Course titles,
subtitles, notes, questions, and imported text remain in their original language.
The extension hands authorized task evidence to the local workspace; remote
model use is explicitly configured in the client, not enabled by localization.
Unknown provider diagnostics retain their original wording.

- English support: [HELP.en.md](HELP.en.md)
- 简体中文帮助：[HELP.zh-CN.md](HELP.zh-CN.md)

## Archived screenshots

The following [archived material](store-assets/README.md) uses original demonstration notes and synthetic service responses. The [historical Windows Edge checks](https://github.com/hurry060215-tech/learnnote-assistant/actions/runs/37941628048) cover both languages. The images predate the current pairing flow.

- English: [notes](store-assets/a400df83e450004253d6386847a1bfc5a473e00e/store-en-US-summary-1280x800.png)
  and [transcript](store-assets/a400df83e450004253d6386847a1bfc5a473e00e/store-en-US-transcript-1280x800.png)
- 简体中文：[笔记](store-assets/a400df83e450004253d6386847a1bfc5a473e00e/store-zh-CN-summary-1280x800.png)
  和[字幕](store-assets/a400df83e450004253d6386847a1bfc5a473e00e/store-zh-CN-transcript-1280x800.png)

See the [localization acceptance record](../docs/EXTENSION_LOCALIZATION.md) for
all six issue #144 criteria and the separate installation/permission boundaries.

## Support and policy URLs

- Homepage: https://hurry060215-tech.github.io/learnnote-assistant/
- Privacy policy: https://hurry060215-tech.github.io/learnnote-assistant/privacy.html
- Security policy: https://hurry060215-tech.github.io/learnnote-assistant/security.html
- Support: https://github.com/hurry060215-tech/learnnote-assistant/issues
- Source code: https://github.com/hurry060215-tech/learnnote-assistant
- Existing Chrome listing: https://chromewebstore.google.com/detail/learnnote-%E5%BD%93%E5%89%8D%E8%A7%86%E9%A2%91%E5%8A%A9%E6%89%8B/mncdchpkpikhacmkbanedpppcddapppe

The [submission record](../docs/BROWSER_STORE_SUBMISSION.md) describes past submissions. Check the live listing and its published version separately. The public download page also offers an unpacked extension ZIP.

## Store review notes

1. Install and start LearnNote 0.2.26 or later. Open a video you have permission to use and start playback.
2. Open the side panel and select **Pair with app**. Choose **生成配对码** on the local pairing page. Return to the side panel and enter the eight digits within two minutes.
3. Check the video and subtitle status. Select **Extract transcript** to use existing subtitles without a model. For a clip, choose a custom range such as `01:05` to `01:26`.
4. Review the requested site and local recipient, then select the processing action. If the site permission prompt is dismissed or denied, no task is created.
5. Inspect the new task. To remove the browser grant, match the side panel’s connection number in **设置 → 存储与连接 → 已配对的浏览器** and select **断开**.

Authenticated-page testing requires a reviewer-owned account. No test credentials are bundled. See the [permission rationale](PERMISSION_JUSTIFICATION.md) and [browser pairing guide](../docs/BROWSER_PAIRING.md).

## 简体中文商店文案

**LearnNote 当前视频学习助手**

把 Chrome 或 Edge 中正在看的视频交给已配对的本机 LearnNote 工作台。可以整理完整视频，也可以用播放位置或时间码选一段。

有字幕时，可以直接保存带时间点的原文，搜索一句话并回到视频核对。需要生成总结或结合画面整理笔记时，请先在工作台配置模型。页面访问由你逐站授权。扩展不录制标签页，不绕过 DRM、付费墙或站点权限，不修改课程学习进度。
