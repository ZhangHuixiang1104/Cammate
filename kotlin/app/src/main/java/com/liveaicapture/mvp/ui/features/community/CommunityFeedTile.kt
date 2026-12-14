package com.liveaicapture.mvp.ui.features.community

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.MoreHoriz
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil.request.ImageRequest
import okhttp3.Headers
import com.liveaicapture.mvp.data.CommunityPostItem
import com.liveaicapture.mvp.ui.components.PostPhoto
import com.liveaicapture.mvp.ui.components.photoAspect
import com.liveaicapture.mvp.ui.support.postPreviewUrl
import com.liveaicapture.mvp.ui.support.scopedImageKey
import com.liveaicapture.mvp.ui.theme.CamBorder

@Composable
fun CommunityFeedTile(post: CommunityPostItem, authHeader: String, canDelete: Boolean, deleting: Boolean,
    onClick: () -> Unit, onRelay: () -> Unit, onDeletePost: () -> Unit, relayLabel: String) {
    var menu by remember(post.id) { mutableStateOf(false) }
    val context=LocalContext.current
    val url=postPreviewUrl(post.imageUrl)
    val request=remember(url, authHeader, context) {
        ImageRequest.Builder(context).data(url).crossfade(true)
            .memoryCacheKey(scopedImageKey(url,authHeader)).diskCacheKey(scopedImageKey(url,authHeader))
            .headers(Headers.Builder().apply { if(authHeader.isNotBlank()) add("Authorization",authHeader) }.build()).build()
    }
    Card(Modifier.fillMaxWidth(), shape=RoundedCornerShape(14.dp), border=BorderStroke(1.dp,CamBorder),
        colors=CardDefaults.cardColors(containerColor=MaterialTheme.colorScheme.surface)) {
        PostPhoto(request,post.caption.ifBlank {"社区作品"},
            Modifier.fillMaxWidth().aspectRatio(photoAspect(post.imageWidth,post.imageHeight)).clickable(onClick=onClick),
            contentScale=ContentScale.Fit)
        Column(Modifier.padding(start=11.dp,end=7.dp,top=10.dp,bottom=4.dp),verticalArrangement=Arrangement.spacedBy(4.dp)) {
            if(post.caption.isNotBlank()) Text(post.caption,style=MaterialTheme.typography.bodyMedium,
                maxLines=2,overflow=TextOverflow.Ellipsis,modifier=Modifier.clickable(onClick=onClick))
            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                Text(post.userNickname,style=MaterialTheme.typography.labelSmall,modifier=Modifier.weight(1f),
                    color=MaterialTheme.colorScheme.onSurfaceVariant,maxLines=1,overflow=TextOverflow.Ellipsis)
                Text("♡ ${post.likeCount}",style=MaterialTheme.typography.labelSmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
                Box {
                    IconButton(onClick={menu=true},modifier=Modifier.size(40.dp)) {
                        Icon(Icons.Outlined.MoreHoriz,"作品操作",Modifier.size(19.dp))
                    }
                    DropdownMenu(expanded=menu,onDismissRequest={menu=false}) {
                        DropdownMenuItem(text={Text(relayLabel)},onClick={menu=false;onRelay()})
                        if(canDelete) DropdownMenuItem(text={Text(if(deleting) "删除中" else "删除")},
                            enabled=!deleting,onClick={menu=false;onDeletePost()})
                    }
                }
            }
        }
    }
}
