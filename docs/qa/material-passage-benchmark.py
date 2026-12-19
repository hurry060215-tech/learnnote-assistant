"""Time the same in-memory excerpt selection in each checkout.

Run this file with the absolute path to a trusted LearnNote checkout as its
only argument. Use the same Python environment in both runs. The supplied
evidence is synthetic and the probe never opens a model connection.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time
from unittest.mock import patch


def run(checkout: Path) -> dict:
    sys.path.insert(0, str(checkout.resolve(strict=True) / "backend"))
    from app.routers import library

    rows = []
    for number in range(1, 601):
        text = "这是收集的实验资料，按时间顺序排列。" * 100 + f"本节编号为 {number - 1}。"
        if number == 488:
            text += "拓扑排序适用于有向无环图。"
        rows.append({"text": text, "locator": f"section {number}", "evidence_id": f"m{number}",
                     "metadata": {}, "source_type": "document"})

    elapsed = []
    for _ in range(8):
        start = time.perf_counter()
        with patch.object(library, "material_anchors", return_value=rows):
            answer = library.api_material_ask("fixture", {"question": "拓扑排序适用于什么样的图？", "skill_id": "note.qa"})
        elapsed.append(1000 * (time.perf_counter() - start))
    return {
        "characters": sum(len(row["text"]) for row in rows),
        "sources": answer["evidence_ids"],
        "term_visible": "拓扑排序" in answer["answer"],
        "median_ms": statistics.median(elapsed[1:]),
        "measurements_ms": elapsed[1:],
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python material-passage-benchmark.py /path/to/checkout")
    with tempfile.TemporaryDirectory(prefix="learnnote-passages-") as folder:
        os.environ["LEARNNOTE_DATA_DIR"] = folder
        print(json.dumps(run(Path(sys.argv[1])), ensure_ascii=False, indent=2))
