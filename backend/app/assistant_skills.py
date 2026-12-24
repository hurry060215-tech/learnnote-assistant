"""Explicit, inspectable application skills. Navigation is proposed, never executed here."""
from __future__ import annotations
import importlib.util
import json
import re
import threading
from datetime import datetime, timezone
from uuid import uuid4
from urllib.parse import urlsplit
from . import APP_VERSION
from .config import DATA_DIR, LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
from .storage import atomic_write_text
from .document_exports import sanitize_export_text

from .assistant_product_help import ACTION_LABELS, PRODUCT_GUIDES, product_guides
from .qa_passages import whole_document_request
from .skill_cards import registered_skills, skill_card

SKILLS = registered_skills()
BY_ID={skill["id"]:skill for skill in SKILLS}
_lock=threading.RLock()


def _source_related_question(question: str) -> bool:
    """Return whether a question explicitly asks us to read the selected source.

    A selected note is context available to the user, not an instruction to
    ground every turn in it.  Keep this deliberately conservative so ordinary
    knowledge questions remain ordinary chat.
    """
    q = re.sub(r"\s+", "", str(question or "").casefold())
    if not q:
        return False
    return bool(re.search(
        r"这(?:段|篇|份|个)(?:内容|视频|笔记|资料|课|课程)?|"
        r"当前(?:笔记|内容|资料|视频)|本文|原文|字幕|转写|"
        r"(?:材料|文档|笔记|资料|课程)(?:里|中)|根据(?:这份|当前|上面|原文)|"
        r"讲了什么|主要讲什么|核心内容|重点是什么|"
        r"解释(?:一下)?(?:这|该|当前)|"
        r"从(?:这份|当前|原文)|"
        r"(?:这|该)(?:一节|一课|个视频)的",
        q,
    ))

_SEARCH_PREFIX = re.compile(
    r"^\s*(?:(?:请|帮我|给我)\s*){0,2}(?:在\s*)?"
    r"(?:搜索资料库|搜索资料|搜索笔记|资料库(?:里|中)?(?:搜索|查找)|查找资料)[:：\s]*"
)
_EXPLICIT_SOURCE = re.compile(
    r"^(?:请|帮我|给我|根据|结合|从|用|解释|分析|总结|概括|提取|列出|整理|一下|简要){0,5}"
    r"(?:这份|这篇|这节|这段|这个|当前|该)(?:笔记|资料|文档|内容|视频|课程|原文|字幕|课)"
    r"(?:中|里|内|关于|讲|提到|说|[，,。？?]|$)"
)
_HELP = re.compile(
    r"界面|弹窗|关闭|工作台|主题|夜间|深色|字号|字体|外观|按钮|打不开|找不到|报错|卡住|没反应|"
    r"连接不上|删除|清理|导出|导入|怎么用|如何使用|怎么操作|如何操作|在哪里|在哪[里儿]?|设置|配置|"
    r"软件|客户端|功能|skill|返回|登录|账号"
)
_OUTLINE = re.compile(
    r"(?:笔记|资料|内容)(?:生成|整理|列出|提取|做|的)?(?:一[份个])?(?:目录|大纲)|"
    r"(?:生成|整理|列出|提取)(?:当前|这份|这篇)?(?:笔记|资料|内容)?(?:的)?(?:目录|大纲)"
)


def _choose_skill(question: str, has_source: bool, previous: str) -> str:
    q = re.sub(r"\s+", "", question.casefold())
    if _SEARCH_PREFIX.match(question):
        return "library.search"
    explicit = _EXPLICIT_SOURCE.match(q) or re.match(
        r"^(?:请|帮我|请帮我)?(?:总结|解释|概括|分析)(?:一下)?(?:这份|这篇|当前)(?:资料|笔记|文档|视频)的", q
    )
    if re.search(r"配对码|(?:显示|出现|为什么|为啥|怎么消除|提示).{0,10}(?:待核对|未找到支持来源|仅定位到来源)", q):
        return "product.help"
    if not explicit:
        if whole_document_request(question):
            return "note.qa"
        if product_guides(q) and not _OUTLINE.search(q):
            return "product.help"
        if re.search(r"检查环境|当前环境|运行状态|多少任务|当前版本|队列状态", q):
            return "product.status"
        if _HELP.search(q) and not re.match(r"^[a-z]+怎么用", q):
            return "product.help"
        if re.search(r"搜索资料|搜索笔记|资料库搜索|查找资料", q):
            return "library.search"
    if previous in BY_ID and re.fullmatch(r"(那|然后|接下来|下一步|继续|为什么|怎么弄|怎么做|再详细一点|说详细点)[呢啊吗？?！!。.]*", q):
        return previous
    if _OUTLINE.search(q):
        return "note.outline"
    if previous == "note.qa" and has_source and re.match(r"^[a-z]+怎么用", q):
        return "note.qa"
    if explicit or (has_source and _source_related_question(q)):
        if re.search(r"自测|测验|出题|考考", q):
            return "study.quiz"
        if re.search(r"总结|概括|摘要|主要讲|核心内容", q):
            return "note.summary"
        return "note.qa"
    return "general.chat"


def resolve_skill(question: str, requested: str, has_source: bool, previous_skill: str = "") -> dict:
    if requested != "auto" and requested not in BY_ID:
        raise ValueError("unknown_skill")
    chosen = _choose_skill(question, has_source, previous_skill) if requested == "auto" else requested
    reason = "根据问题和可用上下文自动选择" if requested == "auto" else "用户选择"
    if chosen == "general.chat" and product_guides(question):
        chosen, reason = "product.help", "使用本机的 LearnNote 操作说明"
    skill=BY_ID[chosen]
    return {
        "skill":skill,
        "reason":reason,
        "needs_source":skill["requires_source"] and not has_source,
        "reads_notes":skill["scope"] in {"source","library"},
        "source_scope": "source" if skill["scope"] == "source" else "library" if skill["scope"] == "library" else "none",
        "automatic_actions":False,
    }

def history() -> list[dict]:
    path=DATA_DIR/"assistant-history.json"
    with _lock:
        if not path.is_file():return []
        value=json.loads(path.read_text(encoding="utf-8"))
        return value.get("turns",[])[-80:]

def record_turn(question: str, result: dict, *, conversation_id: str = "") -> dict:
    item={"id":uuid4().hex,"created_at":datetime.now(timezone.utc).isoformat(),"question":sanitize_export_text(question[:1000]),"answer":sanitize_export_text(result.get("answer","")[:24000]),"skill":result["skill"],"source":result.get("source","local"),"actions":result.get("actions",[]),"citations":result.get("citations",[]),"execution":result.get("execution",{})}
    if conversation_id:
        item["conversation_id"] = conversation_id
    with _lock:
        items=history()+[item]
        atomic_write_text(DATA_DIR/"assistant-history.json",json.dumps({"schema_version":1,"turns":items[-80:]},ensure_ascii=False))
    return item

def clear_history():
    with _lock:
        atomic_write_text(DATA_DIR/"assistant-history.json",'{"schema_version":1,"turns":[]}')

GUIDES=[
    *PRODUCT_GUIDES,
    (r"主题|夜间|深色|字号|字体|外观|动效", "阅读与外观", "侧栏的主题按钮可以切换深浅主题；设置 → 阅读与外观可调整字号、密度和完成通知。动效跟随系统的减少动态效果设置。", "settings_appearance"),
    (r"风格|模板|格式|深度|生成偏好", "生成偏好", "在设置 → 笔记与模板中选择默认风格、格式和额外要求；创建任务时也可以为本次内容单独调整。修改设置只影响后续任务，不会覆盖已生成的笔记。", "settings_notes"),
    (r"报错|失败|卡住|没反应|连接不上|打不开|error|timeout", "检查处理问题", "先查看当前任务的状态和错误提示，再检查来源是否可访问、模型连接和转写组件。不要反复提交相同任务；已有媒体可以恢复处理。打开处理记录可查看诊断或导出脱敏支持包。", "diagnostics"),
    (r"模型|key|密钥|供应商", "配置文字模型", "打开设置 → AI 模型，选择供应商并填写模型与 Key。可以先发现模型，再测试连接，最后保存模型连接。桌面端可把 Key 存在系统凭据库；不需要注册 LearnNote 账号。", "settings_model"),
    (r"转写|字幕.*没有|没有字幕|whisper|语音", "字幕与转写", "有平台或内嵌字幕时优先复用字幕。没有字幕时，在设置 → 字幕与转写选择本地 Whisper 或兼容的远程转写。组件可用不代表模型权重已下载；远程转写复用当前服务地址与 Key，需要服务支持音频接口。", "settings_transcriber"),
    (r"导出|保存.*(?:word|pdf|markdown)", "导出笔记", "先保存修改，在阅读页选择「更多操作 → 导出」。可选 Word、PDF、HTML 或 Markdown。已修改正文时可切换「我的修订」和「原始正文」，分享前核对是否保留「个人补充」。", "export"),
    (r"删除|清理|磁盘|空间|备份|恢复|存储", "数据管理", "在设置 → 存储与连接打开存储管理。清理必须先预览，再由你确认。索引备份包含任务与资料目录、已索引的原文/笔记文字；不含原始视频/文档文件、个人修订和复习数据库，请按私密学习资料保管。默认恢复只处理任务索引；需要完整备份时，应备份整个数据目录。助理不会替你删除、恢复或迁移文件。", "storage"),
    (r"课程|批量|分p|播放列表", "组织课程", "点击侧栏课程，新建分组并选择已有笔记或粘贴链接。保存后可以排序、暂停和提交待处理链接。删除课程分组会保留原始笔记与资料。", "courses"),
    (r"复习|闪卡|测验|自测", "复习与自测", "打开内容后，在学习工具中创建复习卡，先核对并编辑问题和答案再加入复习库。侧栏复习用于评分；设置 → 存储与连接中的复习计划可调整目标与时区。", "review"),
    (r"导入|创建|新建|添加|视频链接|本地视频", "创建笔记", "点击新建笔记，选择视频链接、本地文件或浏览器当前页。生成前可调整风格、格式、深度、画面理解和 OCR。文档导入保留原文；视频通过字幕或转写进入整理流程。", "create"),
    (r"图文|ocr|画面|片段", "视频与画面工具", "打开视频笔记后，在学习工具中选择片段学习或 OCR。片段以本地视频的起止秒数创建新笔记；OCR 展示原帧、文字和置信度，识别结果需要核对。", "tools"),
    (r"登录|账号|账户|联网|隐私", "本地使用", "LearnNote 不要求登录官方账号。资料、笔记和学习记录保存在本机。下载内容会访问来源网站；使用远程模型时，处理所需内容会发送给你配置的服务商。", "settings_storage"),
    (r"返回|关闭|退出", "返回与关闭", "窗口支持返回按钮、右上角关闭、Esc 和点击窗口外的遮罩。尚未保存的重要编辑会先提醒；助手的功能按钮只打开相应界面，不会自动执行删除等操作。", "home"),
]

def _help_matches(question: str) -> list[tuple]:
    return product_guides(question) or [entry for entry in GUIDES if re.search(entry[0], question, re.I)][:2]


def execute_global(skill_id: str, question: str, options=None, *, emit=None, control=None, conversation_id: str = "") -> dict:
    if skill_id not in BY_ID or BY_ID[skill_id]["requires_source"]:raise ValueError("source_skill_requires_existing_endpoint")
    # Direct invocations from older clients can bypass the routing endpoint.
    if skill_id == "general.chat" and product_guides(question):
        skill_id = "product.help"
    result={"skill":BY_ID[skill_id],"source":"local","actions":[],"citations":[],"execution":{"state":"completed","automatic_actions":False}}
    if skill_id=="product.help":
        matches = _help_matches(question)
        if not matches and re.fullmatch(r"(那|然后|接下来|下一步|继续|为什么|怎么弄|怎么做|再详细一点|说详细点)[呢啊吗？?！!。 .]*",question.strip()):
            from .assistant_context import conversation_turns
            turns = conversation_turns(history(), conversation_id, "product.help")
            for previous in reversed(turns):
                matches = _help_matches(previous["question"])
                if matches:
                    break
        if matches:
            result["answer"]="\n\n".join(f"### {title}\n{text}" for _,title,text,_ in matches)
            result["actions"] = [{"id": action, "label": ACTION_LABELS.get(action, "打开" + title)}
                                 for _, title, _, action in matches]
        else:
            result["answer"]="我可以帮助你使用 LearnNote，也可以在你选择来源后总结、解释和自测。\n\n工作台功能包括：内容导入、字幕与画面、OCR、片段学习、课程与批量链接、复习、修订稿导出、索引备份和诊断。\n\n可用 Skills：\n"+"\n".join(f"- **{s['name']}**：{s['description']}" for s in SKILLS)+"\n\n你可以直接问“怎么配置模型”“如何导出 Word”，或从上方选择一个 Skill。无需登录 LearnNote。"
            result["actions"]=[{"id":"create","label":"新建笔记"},{"id":"settings_model","label":"配置模型"}]
    elif skill_id=="product.status":
        from .storage import list_tasks
        tasks=list_tasks();running=sum(t.status in {"queued","running","cancelling"} for t in tasks)
        asr=importlib.util.find_spec("faster_whisper") is not None
        result["answer"]=f"当前版本：{APP_VERSION}\n\n任务记录：{len(tasks)} 个；排队或处理中：{running} 个。\n\n本地转写组件：{'可用' if asr else '尚未安装'}。模型权重是否已下载需要另行检查。\n\n本次只读取本机状态，没有调用远程模型。"
        result["actions"]=[{"id":"settings_transcriber","label":"检查转写设置"}]
    elif skill_id=="library.search":
        from .knowledge import search_evidence
        query = _SEARCH_PREFIX.sub("", question).strip()
        matches=search_evidence(query,6,"lexical")
        result["answer"]=("本地资料中的匹配原文：\n\n"+"\n\n".join(f"**{item.get('title','来源')}** · {item.get('locator','')}\n{str(item.get('text',''))[:900]}" for item in matches)) if matches else "没有找到匹配原文。请换成更具体的关键词，例如“学习率”。"
        result["citations"]=[{"label":item.get("title","出处"),"text":str(item.get("text",""))[:1200],"evidence_id":item["evidence_id"]} for item in matches]
    else:
        from .model_connections import resolve_model_options
        from .models import TaskOptions
        options=resolve_model_options(options or TaskOptions())
        base=getattr(options,"llm_base_url",None) or LLM_BASE_URL
        parsed=urlsplit(base)
        if parsed.scheme not in {"http","https"}:raise ValueError("invalid_model_endpoint")
        from .model_connections import connected_api_key
        explicit_key=getattr(options,"llm_api_key",None) or connected_api_key(options)
        if parsed.hostname in {"localhost","127.0.0.1","::1"}:
            key=explicit_key or "local-no-key"
        else:
            key=explicit_key or (LLM_API_KEY if not getattr(options,"use_saved_connection",False) and base.rstrip("/")==LLM_BASE_URL.rstrip("/") else "")
        if not key:
            result["answer"]="通用问答需要配置文字模型。使用帮助、工作环境和资料搜索可以直接在本机使用。"
            result["actions"]=[{"id":"settings_model","label":"配置文字模型"}]
            result["execution"]["state"]="needs_configuration"
        else:
            from openai import OpenAI
            model=getattr(options,"llm_model",None) or LLM_MODEL
            base=getattr(options,"llm_base_url",None) or LLM_BASE_URL
            from .assistant_context import conversation_turns
            previous=conversation_turns(history(), conversation_id, "general.chat")
            messages=[{"role":"system","content":skill_card("general.chat")["guide"] + "\n你是 LearnNote 的全局助手。当前是通用问答，没有读取用户笔记或文件，也没有浏览网页或执行操作的工具。不要声称已经执行、下载、删除或修改。涉及软件操作时，只根据下面的功能说明回答，未列出的能力不要编造；可以建议使用帮助 Skill 打开操作入口。\n软件功能：\n" + "\n".join(title+"："+text for _,title,text,_ in GUIDES)}]
            for turn in previous:
                if product_guides(turn["question"]):
                    continue
                messages.extend([{"role":"user","content":turn["question"]},{"role":"assistant","content":turn["answer"][:4000]}])
            messages.append({"role":"user","content":sanitize_export_text(question)})
            from .assistant_stream import StreamFailure, completion_text
            try:
                from .summarizer import chat_completion_provider_kwargs
                with OpenAI(api_key=key,base_url=base,timeout=30,max_retries=0) as client:
                    answer=completion_text(client,model=model,messages=messages,emit=emit,control=control,**chat_completion_provider_kwargs(base))
                result["answer"]=answer
                result["source"]="llm"
            except Exception as exc:
                if emit is not None:
                    raise
                result["answer"]=exc.message if isinstance(exc, StreamFailure) else "当前文字模型连接失败。可以在设置中测试连接；本地使用帮助和资料搜索仍可用。"
                result["execution"]["state"]="failed"
                result["actions"]=[{"id":"settings_model","label":"检查模型连接"}]
    if control is not None:
        control.check()
    try:
        record_turn(question,result,conversation_id=conversation_id)
    except (OSError, ValueError):
        result["warning"]="回答已生成，但全局对话历史未能保存。原历史文件未被覆盖。"
    return result
