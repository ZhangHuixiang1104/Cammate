package com.liveaicapture.mvp.ui.features.camera

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

internal fun guidanceFocusLabel(value: String) = when(value) {
    "framing" -> "构图与边缘"; "lighting" -> "主体光线"; "viewpoint" -> "拍摄角度"
    "pose" -> "人物姿态"; "background" -> "背景关系"; "color" -> "画面色彩"; else -> "拍摄指导"
}

@Composable
internal fun GuidanceCheckList(checks: Map<String, String>) {
    if(checks.isEmpty()) return
    Column(verticalArrangement=Arrangement.spacedBy(8.dp)) {
        Text("本轮观察范围", style=MaterialTheme.typography.titleSmall, color=CameraGold)
        listOf("framing","lighting","viewpoint","pose","background","color").forEach { key ->
            val value=checks[key]
            Row(Modifier.fillMaxWidth()) {
                Text(guidanceFocusLabel(key), Modifier.weight(1f), color=Color.White)
                Text(when(value) { "ok"->"暂未见明显问题";"issue"->"值得留意";"not_applicable"->"本画面不适用";else->"无法确定" },
                    color=if(value=="issue") CameraGold else Color.White.copy(alpha=.65f),
                    style=MaterialTheme.typography.bodySmall)
            }
        }
        Text("基于当前一张画面的判断，不是评分，也不代表已验证前后变化。", style=MaterialTheme.typography.bodySmall,color=Color.White.copy(alpha=.6f))
    }
}
