package com.liveaicapture.mvp.ui.features.camera

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.liveaicapture.mvp.data.CaptureMode
import coil.compose.AsyncImage
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale

@Composable
internal fun CameraTopBar(state: CameraPresentationState,actions: CameraActions) {
    var more by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth().background(CameraBackground),verticalAlignment=Alignment.CenterVertically) {
        IconButton(onClick=actions.onBack) { Icon(Icons.AutoMirrored.Outlined.ArrowBack,"返回",tint=Color.White) }
        Text("实时拍摄",style=MaterialTheme.typography.labelLarge,color=Color.White,modifier=Modifier.weight(1f))
        Box {
            IconButton(onClick=actions.onOpenFlashMenu) {
                Icon(Icons.Outlined.FlashOn,"闪光灯",tint=if(state.flash!=FlashMode.OFF||state.torchEnabled) CameraGold else Color.White)
            }
            DropdownMenu(expanded=state.flashMenuExpanded,onDismissRequest=actions.onDismissFlashMenu) {
                DropdownMenuItem(text={Text("闪光灯关闭")},onClick=actions.onFlashOff)
                DropdownMenuItem(text={Text("闪光灯开启")},onClick=actions.onFlashOn,
                    enabled=state.hasFlashUnit&&state.lens==CameraLens.BACK)
                DropdownMenuItem(text={Text("常亮")},onClick=actions.onTorchOn,
                    enabled=state.hasFlashUnit&&state.lens==CameraLens.BACK)
            }
        }
        Box {
            IconButton(onClick={more=true}) { Icon(Icons.Outlined.Tune,"更多拍摄设置",tint=Color.White) }
            DropdownMenu(expanded=more,onDismissRequest={more=false}) {
                DropdownMenuItem(text={Text(if(state.uiState.aiEnabled) "关闭 AI 辅助" else "开启 AI 辅助")},
                    onClick={more=false;actions.onToggleAi()})
                DropdownMenuItem(text={Text("完整拍摄建议与状态")},onClick={more=false;actions.onToggleAiPanel()})
            }
        }
    }
}

@Composable
internal fun CameraCaptureModes(mode: CaptureMode,onSelect: (CaptureMode) -> Unit) {
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal=12.dp),
        horizontalArrangement=Arrangement.Center,verticalAlignment=Alignment.CenterVertically) {
        CaptureMode.entries.forEach { item ->
            TextButton(onClick={onSelect(item)},contentPadding=PaddingValues(horizontal=12.dp,vertical=8.dp)) {
                Text(item.label,color=if(item==mode) CameraGold else Color.White.copy(alpha=.8f))
            }
        }
    }
}

@Composable
internal fun CameraShutterControls(state: CameraPresentationState,actions: CameraActions) {
    Row(Modifier.fillMaxWidth().padding(horizontal=28.dp,vertical=8.dp),
        horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.CenterVertically) {
        IconButton(onClick=if(state.uiState.lastPhotoUri!=null)actions.onReviewPhoto else actions.onOpenGallery) {
            if(state.uiState.lastPhotoUri!=null)AsyncImage(model=state.uiState.lastPhotoUri,contentDescription="查看刚拍的照片",
                contentScale=ContentScale.Crop,modifier=Modifier.size(38.dp).clip(androidx.compose.foundation.shape.RoundedCornerShape(8.dp)))
            else Icon(Icons.Outlined.Image,"从相册选择",tint=Color.White)
        }
        Box(Modifier.size(76.dp).border(2.dp,Color.White,CircleShape).padding(5.dp)
            .semantics { contentDescription="拍照"; role=Role.Button }
            .background(Color.White,CircleShape).clickable(enabled=state.hasCameraPermission&&state.imageCaptureReady&&state.countdown==0&&!state.captureBusy,
                onClick=actions.onCapture),contentAlignment=Alignment.Center) {
            if(state.captureBusy) CircularProgressIndicator(Modifier.size(28.dp),color=CameraBackground,strokeWidth=2.dp)
            else if(!state.imageCaptureReady) Text("…",color=CameraBackground)
        }
        IconButton(onClick=actions.onSwitchLens,enabled=!state.captureBusy) { Icon(Icons.Outlined.Cameraswitch,"切换前后摄像头",tint=Color.White) }
    }
}
