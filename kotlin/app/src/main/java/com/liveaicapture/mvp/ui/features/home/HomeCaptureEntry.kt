package com.liveaicapture.mvp.ui.features.home

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CameraAlt
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

@Composable
fun HomeCaptureEntry(onCamera:()->Unit) {
    Surface(shape=RoundedCornerShape(22.dp),color=MaterialTheme.colorScheme.primaryContainer){
        Column(Modifier.fillMaxWidth().padding(22.dp),verticalArrangement=Arrangement.spacedBy(14.dp)){
            Row(verticalAlignment=Alignment.CenterVertically){
                Icon(Icons.Outlined.CameraAlt,null,Modifier.size(28.dp),tint=MaterialTheme.colorScheme.primary)
                Spacer(Modifier.width(12.dp))
                Column{
                    Text("AI 辅助拍摄",style=MaterialTheme.typography.titleLarge)
                    Text("实时场景识别 · 构图建议",style=MaterialTheme.typography.bodySmall)
                }
            }
            Text("先拍一张喜欢的。",style=MaterialTheme.typography.headlineSmall)
            Button(onClick=onCamera,shape=RoundedCornerShape(12.dp),
                contentPadding=PaddingValues(horizontal=22.dp,vertical=12.dp)){Text("打开相机")}
        }
    }
}
