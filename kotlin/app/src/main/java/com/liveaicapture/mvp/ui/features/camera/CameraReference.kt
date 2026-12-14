package com.liveaicapture.mvp.ui.features.camera

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shadow
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil.request.ImageRequest
import com.liveaicapture.mvp.data.ShootingReference
import com.liveaicapture.mvp.ui.components.PostPhoto

/** Compact and collapsible; camera controls remain available. */
@Composable
internal fun CameraReference(reference:ShootingReference,server:String,token:String,busy:Boolean,
    onCompare:()->Unit,onClear:()->Unit) {
    var expanded by remember(reference){mutableStateOf(true)}
    val shadow=Shadow(Color.Black.copy(alpha=.9f),blurRadius=6f)
    val labelStyle=MaterialTheme.typography.labelSmall.copy(shadow=shadow)
    Column(Modifier.padding(horizontal=18.dp,vertical=4.dp)) {
        Row(Modifier.fillMaxWidth()) {
            TextButton(onClick={expanded=!expanded},contentPadding=PaddingValues(horizontal=6.dp)){Text(if(expanded)"收起参考" else "展开参考",color=CameraGold,style=labelStyle)}
            Spacer(Modifier.weight(1f))
            TextButton(onClick=onCompare,enabled=!busy,contentPadding=PaddingValues(horizontal=6.dp)){Text(if(busy)"对比中…" else "对比参考",color=CameraGold,style=labelStyle)}
            TextButton(onClick=onClear,contentPadding=PaddingValues(horizontal=6.dp)){Text("结束参考",color=CameraGold,style=labelStyle)}
        }
        if(expanded)Row(horizontalArrangement=Arrangement.spacedBy(12.dp)) {
            val url=server.trimEnd('/')+reference.previewPath
            val key=com.liveaicapture.mvp.ui.support.scopedImageKey(url,"Bearer $token")
            PostPhoto(ImageRequest.Builder(androidx.compose.ui.platform.LocalContext.current)
                .data(url).addHeader("Authorization","Bearer $token").memoryCacheKey(key).diskCacheKey(key).build(),
                "当前拍摄参考",Modifier.size(54.dp,68.dp),ContentScale.Fit)
            Text(reference.goal,color=androidx.compose.ui.graphics.Color.White,
                style=MaterialTheme.typography.bodySmall.copy(shadow=shadow),maxLines=3,
                overflow=TextOverflow.Ellipsis,modifier=Modifier.weight(1f))
        }
    }
}
