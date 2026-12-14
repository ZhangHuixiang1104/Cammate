package com.liveaicapture.mvp.ui.features.camera

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shadow
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.liveaicapture.mvp.data.CameraUiState

@Composable
internal fun CameraSceneStatus(state: CameraUiState,modifier: Modifier) {
    val enabled=state.aiEnabled
    Row(modifier.fillMaxWidth().padding(horizontal=16.dp,vertical=12.dp),verticalAlignment=Alignment.CenterVertically) {
        val shadow=Shadow(Color.Black.copy(alpha=.8f),blurRadius=5f)
        Text("实时场景识别",color=Color.White,style=MaterialTheme.typography.labelSmall.copy(shadow=shadow))
        Spacer(Modifier.width(10.dp))
        Text(if(!enabled) "已关闭" else if(state.settings.captureMode!=com.liveaicapture.mvp.data.CaptureMode.AUTO) "模式："+state.settings.captureMode.label else if(state.sceneConfidence>0) state.detectedScene.label else "等待识别",
            color=Color.White,style=MaterialTheme.typography.titleSmall.copy(shadow=shadow),modifier=Modifier.weight(1f))
    }
}

@Composable
internal fun CameraGuidance(state: CameraPresentationState,actions: CameraActions,compact: Boolean) {
    val ui=state.uiState
    val haptic=androidx.compose.ui.platform.LocalHapticFeedback.current
    androidx.compose.runtime.LaunchedEffect(ui.guidanceState,ui.guidanceStale) {
        if(ui.guidanceState=="ready" && !ui.guidanceStale) haptic.performHapticFeedback(androidx.compose.ui.hapticfeedback.HapticFeedbackType.LongPress)
    }
    Column(Modifier.fillMaxWidth().heightIn(max=if(compact) 146.dp else 176.dp)
        .verticalScroll(rememberScrollState()).padding(horizontal=18.dp,vertical=4.dp)) {
        Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
            Icon(Icons.Outlined.AutoAwesome,null,tint=CameraGold,modifier=Modifier.size(17.dp))
            Spacer(Modifier.width(6.dp))
            Text(if(ui.guidanceStale) "上次建议" else when(ui.guidanceState){"ready"->"可以拍";"hold"->"保持取景";"adjust"->guidanceFocusLabel(ui.guidanceFocus);else->"拍摄建议"},color=CameraGold,style=MaterialTheme.typography.titleSmall,modifier=Modifier.weight(1f))
            TextButton(onClick={actions.onToggleAutoGuidance(!ui.autoGuidanceEnabled)},enabled=ui.aiEnabled) {
                Text(if(ui.autoGuidanceEnabled && ui.guidanceState in setOf("ready","hold")) "等待换景" else if(ui.autoGuidanceEnabled) "连续中" else "连续指导",color=if(ui.autoGuidanceEnabled) CameraGold else Color.White.copy(alpha=.7f))
            }
            TextButton(onClick=actions.onRequestAnalyze,enabled=ui.aiEnabled&&!ui.analyzingTips) {
                Text(if(ui.analyzingTips) "观察中…" else "更新",color=if(ui.aiEnabled) CameraGold else Color.Gray)
            }
        }
        Text(if(!ui.aiEnabled) "AI 辅助已关闭，你仍可以拍照和手动调节。" else ui.tipText,
            color=Color.White,style=MaterialTheme.typography.bodyMedium,maxLines=if(compact) 2 else 3,overflow=TextOverflow.Ellipsis)
        if(ui.guidanceOptional.isNotBlank()&&!ui.guidanceStale) Text("可选："+ui.guidanceOptional,
            color=Color.White.copy(alpha=.82f),style=MaterialTheme.typography.bodySmall,maxLines=2,overflow=TextOverflow.Ellipsis)
        Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
            val followUpStatus = when {
                ui.analyzingTips -> "正在观察新画面，保留上次建议"
                ui.guidanceStale -> if(ui.autoGuidanceEnabled) "画面已更新，连续指导将继续跟进" else "画面已更新，点更新重新观察"
                ui.guidanceState in setOf("ready","hold") -> "已可拍 · 明显换景或点更新后再观察"
                ui.guidanceRepeated -> "第${ui.sessionTipCount}轮返回相同建议，未重复播报"
                ui.guidanceProgress.isNotBlank() -> ui.guidanceProgress
                ui.autoGuidanceEnabled && ui.sessionTipCount > 0 -> "第${ui.sessionTipCount}轮已完成 · 连续指导中"
                ui.autoGuidanceEnabled -> "连续指导已开启，正在准备观察"
                ui.frameStable -> "取景稳定"
                else -> "手持取景中，仍可点更新"
            }
            Text(if(ui.aiEnabled) followUpStatus else "",color=CameraGold,style=MaterialTheme.typography.bodySmall,
                modifier=Modifier.weight(1f),maxLines=2,overflow=TextOverflow.Ellipsis)
            if(ui.guidanceState in setOf("ready","hold")) TextButton(onClick=actions.onRefineGuidance,enabled=!ui.analyzingTips&&ui.aiEnabled) {Text("再优化一步",color=CameraGold,style=MaterialTheme.typography.labelSmall)}
            TextButton(onClick=actions.onToggleAiPanel) { Text("完整建议 ›",color=Color.White.copy(alpha=.75f),style=MaterialTheme.typography.labelSmall) }
        }
        HorizontalDivider(color=Color.White.copy(alpha=.12f))
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun CameraGuidanceDetails(state: CameraPresentationState,onGoal: (String)->Unit,onDismiss: () -> Unit) {
    ModalBottomSheet(onDismissRequest=onDismiss,containerColor=CameraBackground,contentColor=Color.White) {
        Column(Modifier.fillMaxWidth().heightIn(max=500.dp).verticalScroll(rememberScrollState()).padding(22.dp),
            verticalArrangement=Arrangement.spacedBy(18.dp)) {
            Text("AI 拍摄建议",style=MaterialTheme.typography.titleLarge,color=CameraGold)
            OutlinedTextField(value=state.uiState.shootingGoal,onValueChange={onGoal(it.take(160))},
                label={Text("这次想怎么拍")},placeholder={Text("例如：自然的人像，简洁的背景")},
                modifier=Modifier.fillMaxWidth(),maxLines=3)
            Text(if(state.uiState.aiEnabled) state.uiState.tipText else "AI 辅助已关闭",style=MaterialTheme.typography.bodyLarge)
            if(state.uiState.guidanceObservation.isNotBlank()) Text("当前观察："+state.uiState.guidanceObservation,style=MaterialTheme.typography.bodyMedium)
            if(state.uiState.guidanceOptional.isNotBlank()) Text("可选优化："+state.uiState.guidanceOptional,color=CameraGold)
            GuidanceCheckList(state.uiState.guidanceChecks)
            if(state.uiState.aiEnabled&&state.uiState.moveHintText.isNotBlank()) Text(state.uiState.moveHintText,color=CameraGold)
            if(state.uiState.statusText.isNotBlank()) Text(state.uiState.statusText,style=MaterialTheme.typography.bodySmall)
            Text("每次分析当前一张图片。连续指导默认关闭；开启后，有重要问题时约18秒复核；可以拍后保持结论，不继续挑问题。明显换景最快10秒后重新分析，也可主动点更新。手持波动最多额外等待约4秒，不会一直挡住分析。实际间隔还受网络、分析耗时和限流影响，并使用现有模型额度。",style=MaterialTheme.typography.bodySmall,color=Color.White.copy(alpha=.7f))
            TextButton(onClick=onDismiss) { Text("回到拍摄",color=CameraGold) }
        }
    }
}
