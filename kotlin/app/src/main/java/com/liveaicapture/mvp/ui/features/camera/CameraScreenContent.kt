package com.liveaicapture.mvp.ui.features.camera

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

internal val CameraBackground=Color(0xFF151714)
internal val CameraGold=Color(0xFFE4C58C)

/** Layout only: overlays never take width away from the measured camera viewport. */
@Composable
internal fun CameraScreenContent(state: CameraPresentationState,actions: CameraActions,
    previewContent: @Composable BoxScope.() -> Unit) {
    CameraSystemBars()
    BoxWithConstraints(Modifier.fillMaxSize().background(CameraBackground)) {
        val compact=maxHeight<640.dp
        Column(Modifier.fillMaxSize()) {
            CameraTopBar(state,actions)
            Box(Modifier.fillMaxWidth().weight(1f).clipToBounds().background(Color.Black)) {
                previewContent()
                if(!state.hasCameraPermission) Column(Modifier.align(Alignment.Center).padding(24.dp),
                    horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.spacedBy(12.dp)) {
                    Text("允许使用相机，开始实时拍摄",color=Color.White)
                    Button(onClick=actions.onRequestPermission) { Text("开启相机权限") }
                }
                if(state.activeSheet!=null) Box(Modifier.matchParentSize().clickable(
                    indication=null,interactionSource=remember { MutableInteractionSource() },onClick=actions.onDismissSettings))
                CameraSceneStatus(state.uiState,Modifier.align(Alignment.TopStart))
                state.uiState.shootingReference?.let{reference ->
                    Box(Modifier.align(Alignment.TopStart).padding(top=38.dp).widthIn(max=260.dp)) {
                        CameraReference(reference,state.uiState.settings.serverUrl,state.referenceToken,state.uiState.analyzingTips,
                            actions.onCompareReference,actions.onClearReference)
                    }
                }
                CameraQuickControls(state,actions,Modifier.align(Alignment.CenterEnd))
                CameraAdjustmentPanel(state,actions,Modifier.align(Alignment.CenterEnd).padding(end=60.dp))
                if(state.countdown>0) Text(state.countdown.toString(),color=Color.White,fontSize=64.sp,
                    modifier=Modifier.align(Alignment.Center))
            }
            CameraGuidance(state,actions,compact)
            CameraCaptureModes(state.uiState.settings.captureMode,actions.onSelectCaptureMode)
            CameraShutterControls(state,actions)
        }
    }
    if(state.aiPanelDetailed) CameraGuidanceDetails(state,actions.onShootingGoal,actions.onToggleAiPanel)
}
