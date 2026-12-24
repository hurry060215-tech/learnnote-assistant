"""Local answers to product questions with verifiable navigation paths."""

from __future__ import annotations

import re

# Specific questions take priority over generic "failed", "course" or "model"
# matches. Never infer a user's download, account or access state from a label.
PRODUCT_GUIDES = (
    (
        r"待核对|未找到支持来源|仅定位到来源|需回源核对|来源核对|核对标记|出处区|"
        r"笔记.{0,8}(?:出处|来源).{0,6}(?:不足|未验证|提示|核对|判断)|原文(?:是否|直接)支持",
        "怎样核对出处",
        "旧笔记里的「待核对」表示当时没能确认原文直接支持这句话。找到相关段落只说明可以从那里开始核对。"
        "翻译、换一种说法或省略上下文都可能影响匹配。仅凭这个提示，无法判断视频下载、转写或网站访问是否出错。\n\n"
        "打开笔记，点时间或「来源」，对照前后字幕、画面或资料原文。新版把核对信息放在独立的出处区。"
        "可以在「我的补充」里写下你核对后的理解。",
        "select_note",
    ),
    (
        r"配对码|浏览器(?:扩展|插件)|扩展程序|侧栏配对|learnnote(?:扩展|插件)|(?:插件|扩展)(?:侧栏|交接|安装|配对|连接|下载|更新|在哪|怎么|如何|打不开)|"
        r"(?:安装|下载|连接|配对|添加|加载|启用|使用|更新|打开|重装|找不到|怎么弄|怎么用|教我用)(?:一下|这个|那个|你的|learnnote){0,3}(?:扩展|插件)|"
        r"(?:chrome|edge|火狐|firefox)(?:上|里|的)?(?:扩展|插件)|"
        r"(?:支持|能用|可以用|兼容)(?:chrome|edge|火狐|firefox)(?:浏览器)?[呢吗么啊呀？?]*$|"
        r"(?:chrome|edge|火狐|firefox)(?:(?:支持|可以用|能用)[呢吗么啊呀？?]*$|装.{0,6}learnnote)|"
        r"^(?:扩展|插件)[呢吗啊呀？?]*$|(?:教我|怎么|如何)(?:弄|用|装|配置|连接)(?:这个|那个|你的|learnnote)?插件",
        "安装并连接浏览器扩展",
        "当前只提供 Chrome 和 Edge 侧栏扩展。普通链接和本地文件可直接在工作台添加。\n\n"
        "1. 打开 LearnNote，从[官网下载扩展 ZIP](https://hurry060215-tech.github.io/learnnote-assistant/#extension)，解压并保留文件夹。\n"
        "2. 在地址栏打开 `chrome://extensions` 或 `edge://extensions`，启用「开发者模式」，"
        "选择「加载已解压的扩展程序」，选中直接包含 `manifest.json` 的文件夹。\n"
        "3. 在工作台打开「设置 → 存储与连接 → 生成配对码」，2 分钟内在扩展侧栏输入 8 位配对码。过期后重新生成。\n"
        "4. 在视频页面播放几秒，核对标题、分 P 和提交范围，确认所需站点权限后再发送。",
        "settings_storage",
    ),
    (
        r"笔记生成(?!目录|大纲)|(?:创建|整理|生成)笔记(?:的)?(?:设置|步骤|流程)|(?:如何|怎么|为什么|没法|无法|不能|不会|重新).{0,10}生成(?:总结|视频|图文|学习)?笔记|"
        r"生成(?:总结|图文)?笔记(?:失败|报错|卡住|怎么|在哪|需要|没有|不行|很慢|[？?]|$)|"
        r"^(?:帮我|给我|请)?生成(?:一[篇份个])?笔记[吧呢吗啊呀？?]*$",
        "从材料开始生成笔记",
        "在首页粘贴链接或选择本地文件。有字幕时可先保存原文。"
        "要生成总结，请在「设置 → AI 模型」测试并保存文字模型，再回到任务选择整理方式。"
        "使用远程模型时，所需材料会发给所选服务商。已有字幕的任务可从原任务重试生成。",
        "create",
    ),
    (
        r"step[_-]?plan|阶跃星辰.{0,10}(?:模型|配置|接入|密钥|连接|套餐)|"
        r"(?:模型|配置|接入|密钥|连接|套餐).{0,10}阶跃星辰",
        "接入阶跃星辰 Step Plan",
        "在「设置 → AI 模型」选择「阶跃星辰 Step Plan」。服务地址为 `https://api.stepfun.com/step_plan/v1`，"
        "型号可填 `step-3.7-flash`。只在设置中填入密钥，点「测试连接」，通过后点「保存模型连接」。"
        "连接测试会向该服务发送短请求，可能消耗套餐额度。",
        "settings_model",
    ),
)

ACTION_LABELS = {
    "select_note": "选择笔记",
    "settings_storage": "打开存储与连接",
    "create": "新建笔记",
    "settings_model": "打开模型设置",
}


def product_guides(question: str) -> list[tuple]:
    compact = re.sub(r"\s+", "", question.casefold())
    return [entry for entry in PRODUCT_GUIDES if re.search(entry[0], compact)][:2]
