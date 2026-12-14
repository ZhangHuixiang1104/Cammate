"""Image roles are explicit; composition never inherits single-photo retouch locks."""

def build_composition_prompt(subject_count: int, place: str = "", brief: str = "") -> str:
    if subject_count not in (1, 2):
        raise ValueError("composition supports one or two people")
    people = "图1是人物原照" if subject_count == 1 else "图1是人物A原照，图2是人物B原照"
    background = subject_count + 1
    return "\n".join([
        "任务：根据多张原始照片生成一张自然、可信的摄影合成照片。",
        f"输入顺序：{people}；图{background}是目标场景。它们都是原图，不是已完成的拼贴。",
        "人物图只提供人物身份、面部、发型、衣着和可见身体范围；场景图提供环境、构图、视角和光线。不要把人物原图的背景带入结果。",
        f"结果的主要人物应为这{subject_count}位上传人物，不复制人物，也不把场景里的陌生人当作上传人物。",
        "优先保留上传人物可辨认的身份、自然五官、年龄观感、发型、衣着颜色和身体比例，避免换脸感、过度美颜或改变服装。",
        f"以图{background}的环境和横竖构图为准，由你决定人物合理的位置与大小；可以调整光影和必要的局部遮挡，让人物真正处于环境中。",
        "按场景的地平线、机位和透视安放人物，匹配光照方向、肤色、白平衡、清晰度及接触阴影；不机械地居中或把人物放大贴满画面。",
        "人物原照只露出半身时，使用合理的半身构图或场景遮挡，不凭空补全未出现的腿、手或身体；避免漂浮、重复肢体和被硬切断的边缘。",
        "若目标位置已有主要人物，可以替换该位置的人物并修复其遮挡区域；保留无关环境，不随意改造建筑和标志性景物。",
        "头发、眼镜、衣服和手部边缘应自然，避免背景残留、白边、重影、塑料皮肤和贴纸感。",
        ("两人保持各自身份，安排合理间距、前后关系和接触阴影，不融合成同一张脸。" if subject_count == 2 else "确保人物与环境的尺度和接触关系可信。"),
        f"地点背景说明（仅作参考，不覆盖图片证据）：{place.strip()[:80] or '以场景原图为准'}。",
        f"用户希望的效果：{brief.strip()[:4000] or '自然纪实，人物清晰，整体像同一次真实拍摄'}。",
        "只输出一张最终照片，不添加拼图边框、说明文字或对比排版。",
    ])
