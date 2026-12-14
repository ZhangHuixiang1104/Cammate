"""Small retrieval regression set, not a general RAG accuracy benchmark."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import load_runtime_env

load_runtime_env()
from app.services.photo_agent.rag import configured_index

QUERIES = [
    ("手机贴着脸拍鼻子特别大，应该怎么调整拍摄距离？", "手机人像的透视与拍摄距离"),
    ("海边人像的地平线穿过脖子，怎样调整机位？", "海边人像与地平线"),
    ("夜景人像糊了，怎样区分手抖和人物运动？", "夜景人像与运动模糊"),
    ("合影边上的人脸被拉伸，大家该怎么站？", "合影与多人站位"),
    ("拍照前预报下雨，有没有阴天和室内的备选？", "下雨与阴天的拍摄备选"),
    ("想把照片调暖一点，但不想肤色变黄。", "白平衡与色彩风格"),
    ("人物手不知道怎么放，如何引导自然动作？", "动作引导与自然表情"),
    ("用户想听摄影建议，是不是一定要生成融合图片？", "摄影建议与图片生成的区别"),
    ("手机没有物理可调光圈，还能让用户直接调光圈值吗？", "光圈与设备能力"),
    ("生成请求超时而且结果待核查，可以反复提交吗？", "云端生成结果待核查"),
]

if __name__ == "__main__":
    index = configured_index()
    rows = []
    for query, expected in QUERIES:
        result = index.search(query, 3)
        titles = [item["title"] for item in result["items"]]
        rows.append(
            {
                "query": query,
                "expected": expected,
                "top3": titles,
                "hit": expected in titles,
            }
        )
    report = {
        "index": index.status(),
        "cases": rows,
        "hits": sum(row["hit"] for row in rows),
        "total": len(rows),
    }
    print(json.dumps(report, ensure_ascii=False))
    raise SystemExit(0 if report["hits"] == report["total"] else 1)
