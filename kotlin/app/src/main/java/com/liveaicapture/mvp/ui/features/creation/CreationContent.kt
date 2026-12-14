package com.liveaicapture.mvp.ui.features.creation

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.liveaicapture.mvp.ui.components.CamMatePage
import com.liveaicapture.mvp.ui.components.FeatureEntry
import com.liveaicapture.mvp.ui.features.creation.CreationPhotoPicker

@Composable
fun CreationContent(photoUri:String?,onPick:()->Unit,openAgent:()->Unit,
    openCompose:()->Unit,openCocreate:()->Unit,openHistory:()->Unit,openRetouch:()->Unit = onPick) {
    CamMatePage(title="创作",topActionText="我的作品",onTopAction=openHistory) {
        item {
            Text("这次想怎样创作？",style=MaterialTheme.typography.titleMedium)
            Spacer(Modifier.height(8.dp))
            Text("直接选一种创作方式，或先和摄影助手聊聊。",style=MaterialTheme.typography.bodyMedium,
                color=MaterialTheme.colorScheme.onSurfaceVariant)
        }

        item {
            OutlinedButton(onClick=openAgent,modifier=Modifier.fillMaxWidth().heightIn(min=48.dp),
                shape=RoundedCornerShape(14.dp)){
                Icon(Icons.Outlined.AutoAwesome,null);Spacer(Modifier.width(10.dp));Text("和摄影助手讨论")
            }
            Text("先聊想法，确认方案后再生成。",Modifier.padding(top=10.dp),
                style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
        }
        item {
            HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant)
            Spacer(Modifier.height(12.dp))
            Text("直接开始",style=MaterialTheme.typography.titleMedium)
            FeatureEntry(Icons.Outlined.Tune,"照片精修","调整人物、光线与色彩，原图交给云端处理",openRetouch)
            FeatureEntry(Icons.Outlined.Image,"虚拟打卡","自己的照片 + 场景图，云端自然融合",openCompose)
            FeatureEntry(Icons.Outlined.People,"双人合影","两张人物照 + 场景图，保留各自特征",openCocreate)
        }
        item { CreationPhotoPicker(photoUri){onPick()} }
        item {
            FeatureEntry(Icons.Outlined.Collections,"作品与创作记录","查看后台进度，找回并保存作品",openHistory)
        }
    }
}
