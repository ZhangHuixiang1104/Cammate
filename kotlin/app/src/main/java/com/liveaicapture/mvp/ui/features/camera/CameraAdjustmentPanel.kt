package com.liveaicapture.mvp.ui.features.camera

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shadow
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.unit.dp
import java.util.Locale

/** Floating controls share the preview; no surface, background plate, or resizing. */
@Composable
internal fun CameraAdjustmentPanel(state: CameraPresentationState,actions: CameraActions,modifier: Modifier) {
    val active=state.activeSheet ?: return
    Column(modifier.width(160.dp).padding(8.dp),horizontalAlignment=Alignment.CenterHorizontally) {
        Row(verticalAlignment=Alignment.CenterVertically) {
            Text(when(active) { CameraSettingSheet.ZOOM->"变焦";CameraSettingSheet.EXPOSURE->"曝光";else->"定时" },
                color=Color.White,style=TextStyle(shadow=Shadow(Color.Black,blurRadius=6f)),modifier=Modifier.weight(1f))
            TextButton(onClick=actions.onDismissSettings,contentPadding=PaddingValues(4.dp)) { Text("收起",color=CameraGold) }
        }
        when(active) {
            CameraSettingSheet.ZOOM -> {
                FloatingValue(String.format(Locale.ROOT,"%.1f×",state.zoomRatio))
                if(state.maxZoomRatio>state.minZoomRatio) Slider(value=state.zoomRatio.coerceIn(state.minZoomRatio,state.maxZoomRatio),
                    onValueChange=actions.onZoomRatioChange,valueRange=state.minZoomRatio..state.maxZoomRatio)
                else FloatingValue("当前镜头不支持变焦")
            }
            CameraSettingSheet.EXPOSURE -> {
                FloatingValue(String.format(Locale.ROOT,"%+.1f EV",state.exposureIndex*state.exposureStepEv))
                if(state.maxExposureIndex>state.minExposureIndex) Slider(value=state.exposureIndex.toFloat(),
                    onValueChange={actions.onExposureIndexChange(it.toInt().coerceIn(state.minExposureIndex,state.maxExposureIndex))},
                    valueRange=state.minExposureIndex.toFloat()..state.maxExposureIndex.toFloat())
                else FloatingValue("当前镜头不支持曝光补偿")
            }
            CameraSettingSheet.TIMER -> listOf(0,3,5,10).forEach { seconds ->
                TextButton(onClick={actions.onTimerSecChange(seconds)},modifier=Modifier.fillMaxWidth()) {
                    Text(if(seconds==0) "关闭" else "$seconds 秒",color=if(state.timerSec==seconds) CameraGold else Color.White,
                        style=TextStyle(shadow=Shadow(Color.Black,blurRadius=6f)))
                }
            }
            else -> Unit
        }
    }
}

@Composable
private fun FloatingValue(value: String) {
    Text(value,color=CameraGold,style=MaterialTheme.typography.bodyMedium.copy(shadow=Shadow(Color.Black,blurRadius=6f)))
}
