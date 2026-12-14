package com.liveaicapture.mvp.camera

import kotlin.math.hypot

/** 只确认二维落位接近目标，不宣称背景、光线或整张照片已改善。 */
class GuidanceProgress {
    private var streak=0
    fun reset() { streak=0 }
    fun observe(action: String, stable: Boolean, x: Float?, y: Float?, targetX: Float?, targetY: Float?): String {
        if(action!="reframe" || !stable || x==null || y==null || targetX==null || targetY==null) {
            reset();return ""
        }
        if(hypot(x-targetX,y-targetY)<=.06f) streak++ else streak=0
        return if(streak>=3) "位置已接近目标，保持取景；可点更新确认效果" else "按当前建议调整，目标会保留"
    }
}
