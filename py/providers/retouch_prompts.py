"""Prompts for single-photo edits, separate from multi-image scene composition."""

def build_retouch_prompt(preset: str, strength: float, scene: str, brief: str = "") -> str:
    level = "轻度" if strength < .35 else "适中" if strength < .7 else "明显但自然"
    instructions = {
        "bg_cleanup": "清理分散注意力的小块背景杂物，修复移除区域的纹理；保留重要环境和主体。",
        "portrait_beauty": "改善不均匀肤色与小瑕疵，保留皮肤纹理、五官比例和人物辨识度，不磨成塑料脸。",
        "color_grade": "协调曝光、明暗层次、白平衡和色彩，保留细节，避免过饱和与过度锐化。",
    }
    return "\n".join([
        "任务：编辑这一张真实照片，输出一张自然、细节完整的成片。",
        "以原图的主体、身份、衣着、姿态、横竖方向和画幅为基础；不要无意中换人、补肢体或引入新人物。",
        f"编辑程度：{level}。场景提示：{scene or 'general'}，场景以实际图片为准。",
        f"编辑要求：{brief.strip()[:4000] if brief.strip() else instructions.get(preset, instructions['portrait_beauty'])}",
        "只修改完成要求所需的区域和视觉属性。用户明确要求的背景修改可以执行，未要求的主体和环境不要重做。",
        "脸、头发、眼镜、手部与衣服保持真实，避免变形、重影、涂抹边缘和虚假质感。",
        "只返回最终编辑照片，不生成对比拼图、边框或说明文字。",
    ])
