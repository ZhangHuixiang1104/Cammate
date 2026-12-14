package com.liveaicapture.mvp.ui.features.home

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.liveaicapture.mvp.data.CommunityPostItem
import com.liveaicapture.mvp.ui.components.CamMatePage

@Composable
fun HomeContent(posts: List<CommunityPostItem>, authHeader: String, loading: Boolean,
    onCamera: () -> Unit, onGallery: () -> Unit, onPose: () -> Unit,
    onAgent: () -> Unit, onCommunity: () -> Unit, photoUri: String? = null,
    onPost:(Int)->Unit = {onCommunity()},onRecent:()->Unit = {},onEditRecent:()->Unit = {}) {
    CamMatePage(title="",showHeader=false, horizontalPadding=20.dp) {
        item {
            Row(Modifier.fillMaxWidth().padding(vertical=4.dp),verticalAlignment=Alignment.CenterVertically) {
                Text("Cammate",style=MaterialTheme.typography.titleLarge,modifier=Modifier.weight(1f))
                Text("随手记录，认真创作",style=MaterialTheme.typography.labelSmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        item {
            HomeBrandHero()
            Spacer(Modifier.height(16.dp))
            Button(onClick=onCamera, modifier=Modifier.fillMaxWidth().heightIn(min=52.dp), shape=RoundedCornerShape(14.dp)) {
                Icon(Icons.Outlined.CameraAlt,null,Modifier.size(20.dp)); Spacer(Modifier.width(9.dp)); Text("打开相机 · 边拍边指导")
            }
        }
        if(photoUri!=null) item {
            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)) {
                com.liveaicapture.mvp.ui.components.PostPhoto(photoUri,"最近拍摄",Modifier.size(68.dp),androidx.compose.ui.layout.ContentScale.Fit)
                Text("最近拍摄",Modifier.weight(1f),style=MaterialTheme.typography.titleSmall)
                TextButton(onClick=onRecent){Text("查看")}
                TextButton(onClick=onEditRecent){Text("精修")}
            }
        }
        item {
            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween) {
                QuickAction(Icons.Outlined.Image,"相册选图",onGallery,Modifier.weight(1f))
                QuickAction(Icons.Outlined.PersonOutline,"拍摄参考",onPose,Modifier.weight(1f))
                QuickAction(Icons.Outlined.AutoAwesome,"摄影助手",onAgent,Modifier.weight(1f))
            }
        }
        item {
            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                Text("找一点拍摄灵感",style=MaterialTheme.typography.titleMedium,modifier=Modifier.weight(1f))
                TextButton(onClick=onCommunity) { Text("去社区 ›") }
            }
            if(posts.isNotEmpty()) Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(12.dp)) {
                posts.takeLast(2).forEach { HomeInspiration(it,authHeader,{onPost(it.id)},Modifier.weight(1f)) }
            } else Text(if(loading) "正在寻找灵感…" else "先拍一张喜欢的照片，也可以到社区寻找参考。",
                style=MaterialTheme.typography.bodyMedium,color=MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun QuickAction(icon: ImageVector,label: String,onClick: () -> Unit,modifier: Modifier) {
    Column(modifier.clickable(onClick=onClick).padding(horizontal=3.dp,vertical=10.dp),
        horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.spacedBy(7.dp)) {
        Icon(icon,null,tint=MaterialTheme.colorScheme.primary,modifier=Modifier.size(21.dp))
        Text(label,style=MaterialTheme.typography.labelMedium,fontWeight=FontWeight.Normal)
    }
}
