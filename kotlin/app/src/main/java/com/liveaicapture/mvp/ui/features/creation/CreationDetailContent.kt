package com.liveaicapture.mvp.ui.features.creation

import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import coil.request.ImageRequest
import com.liveaicapture.mvp.ui.components.PostPhoto

fun creationStatus(value: String)=when(value){
    "queued"->"等待生成";"running"->"正在创作";"success"->"创作完成"
    "failed"->"创作未完成";"canceled"->"已取消";else->"状态更新中"
}

@Composable
fun CreationDetailContent(detail: CreationDetail,server: String,token: String,busy: Boolean,
    onCancel:()->Unit,onRetry:()->Unit,onSave:()->Unit) {
    Column(verticalArrangement=Arrangement.spacedBy(16.dp)){
        Text(detail.title,style=MaterialTheme.typography.headlineSmall)
        Text(creationStatus(detail.status),color=MaterialTheme.colorScheme.primary)
        if(detail.status in setOf("queued","running")) {
            LinearProgressIndicator(Modifier.fillMaxWidth())
            Text("任务保存在后台，离开后可以从创作记录回来查看。")
        }
        if(detail.placeholder)Text("这是本地占位预览，不是云端生成作品。",color=MaterialTheme.colorScheme.error)
        detail.resultUrl?.let {
            ArtworkPhoto(server,token,detail.previewUrl?:it,"创作结果预览",originalPath=it)
            Button(onClick=onSave,modifier=Modifier.fillMaxWidth(),enabled=!busy){Text("保存到相册")}
        }
        if(detail.resultKind=="text") {
            Text("本条是拍摄指导记录，没有生成图片。",color=MaterialTheme.colorScheme.onSurfaceVariant)
            detail.textResult.forEach { Text(it,style=MaterialTheme.typography.bodyMedium) }
        } else if(detail.status=="success" && detail.resultUrl==null) {
            Text(when(detail.mediaStatus) {
                "expired"->"图片已超过保留期，任务记录仍保留。"
                "missing"->"该记录没有可用的结果文件，不能直接认定为过期。"
                else->"暂时没有可展示的结果图片，请刷新后查看。"
            })
        }
        if(detail.error.isNotBlank()) Text(
            if(detail.errorCode=="image_outcome_unknown") "云端可能已接收请求，结果待核查，暂不重复提交。" else detail.error,
            color=MaterialTheme.colorScheme.onSurfaceVariant)
        if(detail.canCancel)OutlinedButton(onClick=onCancel,enabled=!busy){Text("取消任务")}
        if(detail.canRetry)Button(onClick=onRetry,enabled=!busy){Text("重试创作")}
        if(detail.resultKind=="image"&&detail.referenceUrl==null)
            Text("本条记录没有可用的场景预览。",style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
        detail.referenceUrl?.let { path ->
            Text("本次参考",style=MaterialTheme.typography.titleMedium)
            ArtworkPhoto(server,token,path,"参考照片")
        }
    }
}
