package com.liveaicapture.mvp.ui.preview

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import kotlin.math.sqrt
import kotlin.math.atan2

internal fun computeRotatedAspectRatio(width: Int, height: Int, rotationDegrees: Int): Float {
    val safeWidth = width.coerceAtLeast(1)
    val safeHeight = height.coerceAtLeast(1)
    val swap = rotationDegrees == 90 || rotationDegrees == 270
    val finalWidth = if (swap) safeHeight else safeWidth
    val finalHeight = if (swap) safeWidth else safeHeight
    return finalWidth.toFloat() / finalHeight.toFloat()
}

internal fun blendOffset(previous: Offset?, incoming: Offset?, alpha: Float): Offset? {
    if (incoming == null) return null
    val safe = alpha.coerceIn(0.1f, 0.9f)
    val base = previous ?: incoming
    return Offset(
        x = (base.x + (incoming.x - base.x) * safe).coerceIn(0f, 1f),
        y = (base.y + (incoming.y - base.y) * safe).coerceIn(0f, 1f),
    )
}

internal fun blendRect(previous: Rect?, incoming: Rect?, alpha: Float): Rect? {
    if (incoming == null) return null
    val safe = alpha.coerceIn(0.1f, 0.9f)
    val base = previous ?: incoming
    return Rect(
        left = (base.left + (incoming.left - base.left) * safe).coerceIn(0f, 1f),
        top = (base.top + (incoming.top - base.top) * safe).coerceIn(0f, 1f),
        right = (base.right + (incoming.right - base.right) * safe).coerceIn(0f, 1f),
        bottom = (base.bottom + (incoming.bottom - base.bottom) * safe).coerceIn(0f, 1f),
    )
}

internal fun offsetDistance(a: Offset, b: Offset): Float {
    val dx = (a.x - b.x)
    val dy = (a.y - b.y)
    return sqrt(dx * dx + dy * dy)
}

internal fun rectArea(rect: Rect?): Float {
    if (rect == null) return 0f
    val width = (rect.right - rect.left).coerceAtLeast(0f)
    val height = (rect.bottom - rect.top).coerceAtLeast(0f)
    return width * height
}

internal fun buildMoveHintText(
    bbox: Rect?,
    targetPoint: Offset?,
    subjectCenter: Offset?,
): String {
    val target = targetPoint ?: return ""
    val subject = subjectCenter ?: bbox?.let { Offset((it.left + it.right) * 0.5f, (it.top + it.bottom) * 0.5f) }
        ?: return ""
    val dx = (target.x - subject.x).coerceIn(-1f, 1f)
    val dy = (target.y - subject.y).coerceIn(-1f, 1f)
    val dist = sqrt(dx * dx + dy * dy)
    if (dist < 0.035f) return "主体位置基本理想，可直接拍摄"

    val horiz = when {
        dx > 0.02f -> "右"
        dx < -0.02f -> "左"
        else -> ""
    }
    val vert = when {
        dy > 0.02f -> "下"
        dy < -0.02f -> "上"
        else -> ""
    }
    val direction = (vert + horiz).ifBlank { "微调" }
    val distancePct = (dist * 100f).toInt().coerceIn(1, 99)
    val angleDeg = Math.toDegrees(atan2(-dy.toDouble(), dx.toDouble())).toInt()
    return "移动建议：向${direction}约${distancePct}%（角度${angleDeg}°）"
}

internal fun thirdsCornerLabel(target: Offset): String {
    val x = target.x.coerceIn(0f, 1f)
    val y = target.y.coerceIn(0f, 1f)
    val horizontal = if (x < 0.5f) "左" else "右"
    val vertical = if (y < 0.5f) "上" else "下"
    return horizontal + vertical
}
