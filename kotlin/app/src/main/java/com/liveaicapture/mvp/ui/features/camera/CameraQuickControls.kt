package com.liveaicapture.mvp.ui.features.camera

import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Exposure
import androidx.compose.material.icons.outlined.Timer
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shadow
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.util.Locale

private val toolShadow=Shadow(Color.Black.copy(alpha=.8f),blurRadius=5f)

/** Visible glyphs scale to 70%; transparent buttons retain a 48dp touch target. */
@Composable
internal fun CameraQuickControls(state: CameraPresentationState,actions: CameraActions,modifier: Modifier) {
    Column(modifier.padding(end=4.dp),horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.spacedBy(8.dp)) {
        QuickControl("变焦",state.activeSheet==CameraSettingSheet.ZOOM,actions.onOpenZoom) { color ->
            Text(String.format(Locale.ROOT,"%.1f×",state.zoomRatio),color=color,fontSize=18.sp,style=TextStyle(shadow=toolShadow))
        }
        QuickControl("曝光",state.activeSheet==CameraSettingSheet.EXPOSURE,actions.onOpenExposure) { color ->
            ShadowedToolIcon(Icons.Outlined.Exposure,color)
        }
        QuickControl(if(state.timerSec==0) "定时" else "${state.timerSec}秒",state.activeSheet==CameraSettingSheet.TIMER,actions.onOpenTimer) { color ->
            ShadowedToolIcon(Icons.Outlined.Timer,color)
        }
    }
}

@Composable
private fun ShadowedToolIcon(icon: ImageVector,color: Color) {
    Box(Modifier.size(22.dp)) {
        Icon(icon,null,tint=Color.Black.copy(alpha=.65f),modifier=Modifier.size(22.dp).offset(.7.dp,.7.dp))
        Icon(icon,null,tint=color,modifier=Modifier.size(22.dp))
    }
}

@Composable
private fun QuickControl(label: String,selected: Boolean,onClick: () -> Unit,content: @Composable (Color) -> Unit) {
    val color=if(selected) CameraGold else Color.White
    IconButton(onClick=onClick,modifier=Modifier.size(48.dp)) {
        Column(Modifier.graphicsLayer(scaleX=.7f,scaleY=.7f),horizontalAlignment=Alignment.CenterHorizontally) {
            content(color)
            Text(label,color=color,fontSize=12.sp,lineHeight=16.sp,textAlign=TextAlign.Center,style=TextStyle(shadow=toolShadow))
        }
    }
}
