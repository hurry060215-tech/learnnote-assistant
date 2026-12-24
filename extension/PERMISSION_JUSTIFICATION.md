# Browser extension permission justification

LearnNote hands the current video or a selected segment to a paired local workspace. The learner opens the side panel, checks the source and chooses how to process it. The [manifest](manifest.json) contains no static content scripts.

## Access to sites

| Manifest field | Access | Purpose |
| --- | --- | --- |
| `host_permissions` | `http://127.0.0.1/*` and `http://localhost/*` | Locate a running LearnNote service, complete user-approved pairing, then submit tasks and read the results for this connection. |
| `optional_host_permissions` | `https://*/*` and `http://*/*` describe the eligible sites | The panel requests the current page’s specific origin at the point of use. Without site approval, the extension will not send the media preflight or start the task for that site. |

Opening the panel uses the active tab to inspect the player and captions. The user selects a processing mode and can review **Site permissions and data flow** before sending. The browser may ask for site access. A refusal stops the action. Revoking site access also clears the extension’s corresponding capture state. Existing tasks remain in the workspace. An accessible page may still lack accessible media or subtitles.

## API permissions

| Permission | Use |
| --- | --- |
| `activeTab` | Inspect the tab chosen by the user. |
| `tabs` | Identify the page URL, title and source tab, return to a timestamp and open the local pairing page or a related task. |
| `scripting` | Run packaged detectors in the chosen page and accessible frames on demand. |
| `webRequest` | Collect media, subtitle and manifest request metadata while the tab has an active capture window. |
| `webNavigation` | Identify accessible frames and discard stale evidence when navigation changes. |
| `cookies` | On authorized media preflight or handoff, pass relevant page and media cookies to the local client for the learner’s existing session. The transcript-only handoff omits cookies. |
| `storage` | Keep preferences, a bounded 30-minute candidate recovery cache, site state and an address-specific pairing credential. Candidate records exclude Cookie and Authorization values. The extension limits local storage to trusted extension contexts. |
| `alarms` | Check in with a paired local client about every two minutes while the panel is closed. The heartbeat contains version and protocol data. It does not start page capture. |
| `sidePanel` | Display the current video, source preview, processing choices, scope and progress beside the page. |
| `downloads` | Save an explicitly requested task export from a local LearnNote export URL. Video retrieval runs in the client. |

## Browser pairing

Starting with 0.2.26, the user generates an eight-digit code in the local workspace and enters it into the extension. A code expires in two minutes or after five failed attempts. The grant is specific to a workspace address, browser profile and extension origin. Grants expire after 90 days. Users can disconnect one browser profile without removing another or deleting saved notes. The [pairing guide](../docs/BROWSER_PAIRING.md) describes scope, credential handling and deployment limits.

## Chrome Web Store privacy practices

### Single purpose

识别用户正在看的课程或视频，按选择把整段或指定片段的资料交给已配对的本机 LearnNote 工作台，支持回看原文和整理笔记。

### Data categories

- **Web browsing activity** includes the selected page address and title, accessible frame URLs, media URLs and selected request metadata.
- **Website content** may include limited page context, player metadata, subtitle cues, bounded request bodies and explicitly selected public comments. Community collection is optional.
- **Authentication information** includes relevant session cookies for authorized media and the local workspace pairing credential. Cookies are kept out of model payloads. The pairing credential is used only for requests to its local workspace origin.

The local client can contact the media site or transcription and model services chosen by the user. Review the [data-use disclosure](https://hurry060215-tech.github.io/learnnote-assistant/privacy.html) before choosing a remote provider. The extension does not record browser tabs, change learning progress, bypass access restrictions, run advertising or product analytics, sell data, or send it to a LearnNote-hosted cloud service.

### Remote code and Limited Use

All executable extension code ships in the package. Dynamic injection runs packaged JavaScript or a function defined in the packaged service worker. The extension does not download code for execution. Data is used to provide the user-requested learning features, with no advertising, credit assessment or unrelated profiling.
