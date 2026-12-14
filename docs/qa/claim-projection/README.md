# 笔记语句回查字幕的性能实测

点击任务笔记的来源重建入口会请求 `GET /api/tasks/{id}/claims?rebuild=true`。2026-12-14，在一节真实课的字幕和讲义上，同一请求的中位耗时由 **606.1 ms 降到 16.0 ms**。发布实现使用 Python 标准库。Rust 原型在同一测试中为 14.2 ms。输入已经有笔记和字幕，计时包括从临时任务目录读文件、校验数据、构建证据图、FastAPI 序列化和客户端解析 JSON。

## 测量结果

环境为 Windows 11 x64、Intel Core Ultra 9 285K、CPython 3.12.10。每种实现在同一进程预热一次，各轮以固定随机种子交错运行。每个结果均与基线提交 `04f6cc12` 产生的完整字典做比较，包括原文位置、来源类型、直接证据、候选顺序和修订指纹。表中的 P95 采用最近秩。常规场景各 15 轮，两个 4,096 条压力场景各 9 轮。接口使用进程内 TestClient 和实际任务文件。其余行直接调用产品的 `build_claim_evidence_map`。

| 输入 | 原版中位 / P95（ms） | Python 索引中位 / P95（ms） | Rust 原型中位 / P95（ms） | Python 峰值原版 → 索引（KiB） |
|---|---:|---:|---:|---:|
| MIT 字幕 + 讲义，完整接口 | 606.1 / 665.3 | 16.0 / 17.6 | 14.2 / 18.7 | 另测下行投影 |
| MIT 字幕 + 讲义，122 个句段 | 591.6 / 597.3 | 8.1 / 8.3 | 6.2 / 6.4 | 739.1 → 724.2 |
| 同一节课，48 条构造的语句，含时间引用 | 254.3 / 263.4 | 9.1 / 10.0 | 4.7 / 4.8 | 668.9 → 667.2 |
| 同一节课，仅 1 条时间引用 | 6.1 / 7.7 | 4.3 / 5.1 | 3.1 / 3.4 | 625.3 → 624.6 |
| 4,096 条重复多语言字幕，48 条语句 | 1,304.9 / 1,344.8 | 59.1 / 60.0 | 18.0 / 18.4 | 4,593.9 → 4,619.9 |
| 4,096 条含独有标识符的多语言字幕，48 条语句 | 1,840.9 / 1,902.9 | 67.4 / 68.1 | 25.3 / 26.2 | 5,879.1 → 5,902.3 |

真实输入是 MIT 6.006 第一讲 53 分 21.65 秒的 978 条原始字幕，配合同节课官方六页讲义的文字层。讲义图形和句子切分质量没有单独评分。带时间引用的受控输入用于覆盖时间与词汇同时命中的分支。压力数据混合中英文、组合重音与预组字符、希腊字母、平方单位、全角数字和包含零宽连接符的 emoji。[课程视频与字幕](https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-fall-2011/resources/lecture-1-algorithmic-thinking-peak-finding/) · [课程讲义](https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-fall-2011/resources/mit6_006f11_lec01/)

`tracemalloc` 在独立的一次调用中记录 Python 分配峰值，输入在开始跟踪前已创建，输出包含在峰值中。两个压力场景的峰值分别增加约 26 KiB 和 23 KiB。在一个 8 条中文长字幕、24 个句段的短输入上，原版峰值 31.2 KiB，无分批索引约 116 KiB；按证据量分批后为 37.5 KiB，中位耗时由 2.8 ms 降至 1.9 ms。Rust 原生分配未计入该项测量。上述数字只覆盖这台主机上的本地处理，阅读端渲染、音视频下载、转写和模型生成耗时需要分别测量。

## 实现与交付选择

旧版对每一对“语句 × 证据”重复分词和 Unicode 规范化。48 条语句和 978 条字幕在剖析中触发了 46,944 次整句比较、93,888 次引文规范化。现实现为本批次所需的词建立证据位置表，并按规范化后的整句查找完全匹配的来源。时间范围仍可独立提供候选；排序显式使用证据输入序号打破同分。每条语句最多展示八条来源，所有完整引文仍参与来源类型判定。索引只存在于当前调用内。

Rust 原型通过一次内存调用完成该组语句的分词、候选打分和排序，共用产品的 NFC 引文判定。计时包含 UTF-8 编码、Python 与 Rust 的数据转换和结果重组。长压力场景的原生版本还能节省约 41–42 ms；在读取真实任务文件的讲义回查中节省约 1.8 ms。当前采用纯 Python，维持现有跨平台构建和安装流程。原型保留在本目录供重新评估。

## 复现

从仓库根目录运行，使用包含后端测试依赖的 Python。命令先获取两份 MIT 原始资料，生成讲义文字层。测试机使用 pypdf 6.21.4，未安装可选的 fontTools。VTT、PDF 和提取的 UTF-8 讲义分别应有以下 SHA-256。

```text
212567739ef0eddfc7bb04c5fa5e7dca027ede4edd57828d701e8deb5a76551f  lecture.vtt
dc04facffd88355daf6e3e1620c4e253b84d31dc4bac7417500240f6baf16b66  lecture.pdf
2151ccbb1a2da2e4a859b8cccaf1887779c92906eecb2ee4e82378128bf58a62  lecture-notes.txt
```

```powershell
$bench = "build/claim-projection-bench"
New-Item -Path $bench -ItemType Directory -Force | Out-Null
$course = "https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-fall-2011"
curl.exe --fail --location --output "$bench/lecture.vtt" "$course/f219ea40335d59aca990a5e0d99cdc6d_HtSuA80QTyo.vtt"
curl.exe --fail --location --output "$bench/lecture.pdf" "$course/c32185c7158955425455159a8455298b_MIT6_006F11_lec01.pdf"
@"
from pathlib import Path
from pypdf import PdfReader
folder = Path("$bench")
text = "\n\n".join(page.extract_text() for page in PdfReader(folder / "lecture.pdf").pages)
(folder / "lecture-notes.txt").write_bytes(text.encode("utf-8"))
"@ | python -
$compare = "docs/qa/claim-projection/compare.py"
python $compare "$bench/lecture.vtt" --note "$bench/lecture-notes.txt" --memory
python $compare "$bench/lecture.vtt" --note "$bench/lecture-notes.txt" --route
python $compare "$bench/lecture.vtt" --probes 48 --memory
python $compare --stress dense --probes 48 --runs 9 --memory
python $compare --stress unique --probes 48 --runs 9 --memory
```

对照脚本用 Git 读取固定的旧版匹配代码，需保留基线提交历史。真实讲义的函数输出 SHA-256 为 `583dd5852250d8cfc7ea67231c4de10c01f0d1e603e50714a7f181aaccb500e2`；完整接口使用单独的固定任务 ID，对应 `0e849bb4b84bf00865774d08f263aefac01ff13ab25f96c489482e592fec8457`。

可选 Rust 对照使用 rustc 1.85.1、x86_64-pc-windows-msvc、优化级别 3，无第三方 crate。在已配置 MSVC 链接器的终端运行以下两行，其他场景可在对应命令末尾加上同一 `--rust-library` 参数。测试主机将官方 rustc 和 rust-std 独立组件只解压在 `build`，并校验了官方发布清单中的 SHA-256。[Rust 官方独立工具链说明](https://forge.rust-lang.org/infra/other-installation-methods.html)

```powershell
rustc --edition=2021 --crate-type cdylib -C opt-level=3 docs/qa/claim-projection/rank.rs -o "$bench/rank.dll"
python $compare "$bench/lecture.vtt" --note "$bench/lecture-notes.txt" --rust-library "$bench/rank.dll" --route
```
