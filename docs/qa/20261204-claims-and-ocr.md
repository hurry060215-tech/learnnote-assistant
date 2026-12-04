# 逐条来源与低清画面复测

2026-12-04，Windows、Python 3.12.10、RapidOCR 1.4.4、ONNX Runtime 1.30.0、Pillow 12.3.0。使用仓库固定题目、字体选择和评分规则。全部图片与视频由脚本在本地生成，远程模型请求为 0。

## #129 来源支持与弃权

| 样本 | 本轮结果 |
| --- | --- |
| 60 条公开来源样本 | 24 条应直接支持，识别出 12 条，误报 0 条。其余 12 条释义中，10 条只定位到来源，2 条标作推断。复核门禁 precision 0.75、recall 1.00。 |
| 同组 12 份来源混排 | 正确候选命中 23/24，支持的释义命中 11/12。 |
| 80 条中英文独立语义样本 | 全部弃权。40 条支持释义的召回为 0/40，20 条矛盾与 20 条证据不足也都没有判定。 |
| 其中 10 条画面描述文本 | 全部弃权。6 条支持、2 条矛盾、2 条证据不足。这组没有图片输入。 |

复测另发现一个可限定的字面错误。同一句法文里的 é 使用单码位或组合重音编码时，旧实现把完整相同的引文降为候选。新实现仅在比较时采用 Unicode NFC，原文、跨度、来源字段按原样保存。去掉重音、把 m² 写为 m2 仍需复核。该修复对上述两组报告均未改变一个字节；直接支持仍限完整引文，语义改写与跨模态演绎仍待验证。

历史单课评估报告记录 Stanford CS224N 五条释义均只定位到来源。本次工作区没有该报告指定哈希的完整字幕文件，因此未将其计入本轮实跑。[历史单课输入与结果](../REAL_COURSE_CLAIM_AUDIT_20260924.md)

## #149 本地 OCR

视觉帧 OCR 在解码低对比度单色图时，用该帧已有的最深和最浅灰度拉伸亮度。只调整像素强度，带颜色、全动态范围、纯色的输入保留原图。来源帧和边框坐标不变。缓存键已区分新旧处理。PDF OCR 和画面字幕裁剪流程沿用各自原有输入处理。

| 固定图 | 原始相似度 | 调整后 | 实际识别 |
| --- | ---: | ---: | --- |
| 英文 | 1.000 | 1.000 | LEARNING RATE |
| 中文 | 1.000 | 1.000 | 学习笔记 |
| 代码 | 1.000 | 1.000 | for i in range(3): |
| 公式 | 0.857 | 0.857 | E = mc2，丢失了上标 |
| 幻灯片 | 0.941 | 0.941 | 课程目标2026，丢失了空格 |
| 低清英文 | 0.400 | **0.960** | 从 LEMR KU 变为 LEARNNG RATE，仍缺 I |

同机两次冷缓存运行分别调用 OCR 6 次，用时 3.984 / 4.610 秒，随后读取各自的缓存均为 0 次 OCR，耗时 0.032 / 0.015 秒。每个结果都保留原帧时间和待核对状态。单次时延受机器负载影响。

用同一套低清渲染过程另外检查六个英文标签。NORTH BRIDGE、WATER LEVEL、BAKE AT 180 和 ROUTE 47 的相似度提高，WIND SPEED 与 FIELD NOTES 仍无识别结果。公式预实验中自适应二值化恰好在同一个例子恢复上标，但其识别置信度低于错误的原结果，也使低清英文退化。当前证据不足以支持普遍应用该处理，公式问题保留。

## 长视频抽帧

第一次按固定设置生成 320×180、1 fps 的合成视频，并完成抽帧和拼图。第二次复用同一媒体，重新创建帧和网格并独立计时。两轮均启用进程族采样、512 MiB 父进程内存预算和 512 MiB 剩余磁盘下限。

| 媒体时长 | 首轮总耗时（含生成） | 第二轮仅抽帧 | 取样结果 | 模型调用 |
| --- | ---: | ---: | --- | ---: |
| 30 分钟 | 5.859 s | 1.031 s | 40 帧 / 5 张网格 | 0 |
| 60 分钟 | 10.453 s | 1.218 s | 40 帧 / 5 张网格 | 0 |
| 180 分钟 | 28.687 s | 1.734 s | 40 帧 / 5 张网格 | 0 |

以上测的是抽帧及本地 OCR 路径。要判定是否达到远程视觉调用减少 50% 且事实覆盖不降，还缺同一批带标注内容的新旧视觉路线对照。

## 复现

在项目根目录和已安装项目测试及可选 OCR 依赖的 Python 环境中运行。OCR 首轮输出应使用新的空目录，避免上次的缓存进入首轮计数。

```powershell
$env:PYTHONPATH = "backend"
python scripts/claim-evidence-benchmark.py --output build/renewal-quality/claims60.json
python scripts/claim-semantic-benchmark.py --literal-baseline --output build/renewal-quality/claims80.json
python scripts/ocr-fixture-benchmark.py --output-dir build/renewal-quality/ocr-fresh
foreach ($minutes in @(30, 60, 180)) {
    $seconds = $minutes * 60
    $dir = "build/renewal-quality/frames-$minutes"
    python scripts/long-video-reliability.py --duration-seconds $seconds --frame-interval ($seconds / 40) --max-frames 40 --memory-budget-mb 512 --min-free-disk-mb 512 --sample-process-tree --output-dir $dir
    python scripts/long-video-reliability.py --media "$dir/synthetic-${seconds}s.mp4" --duration-seconds $seconds --frame-interval ($seconds / 40) --max-frames 40 --memory-budget-mb 512 --min-free-disk-mb 512 --sample-process-tree --output-dir "build/renewal-quality/extract-$minutes"
}
```
