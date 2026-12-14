package com.liveaicapture.mvp.ui.features.home

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CameraAlt
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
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

@Composable
private fun photoRequest(post: CommunityPostItem,authHeader: String): ImageRequest {
    val url=postPreviewUrl(post.imageUrl)
    return ImageRequest.Builder(LocalContext.current).data(url).crossfade(true)
        .memoryCacheKey(scopedImageKey(url,authHeader)).diskCacheKey(scopedImageKey(url,authHeader))
        .headers(Headers.Builder().apply { if(authHeader.isNotBlank()) add("Authorization",authHeader) }.build()).build()
}

@Composable
fun HomeInspiration(post: CommunityPostItem,authHeader: String,onClick: () -> Unit,modifier: Modifier) {
    Column(modifier.clickable(onClick=onClick),verticalArrangement=Arrangement.spacedBy(7.dp)) {
        PostPhoto(model=photoRequest(post,authHeader),contentDescription=post.caption.ifBlank { "社区参考" },
            modifier=Modifier.fillMaxWidth().aspectRatio(photoAspect(post.imageWidth, post.imageHeight)).clip(RoundedCornerShape(12.dp)),contentScale=ContentScale.Fit)
        Text(post.caption.ifBlank { post.placeTag.ifBlank { "看看这个画面" } },style=MaterialTheme.typography.bodySmall,
            maxLines=2,overflow=TextOverflow.Ellipsis)
    }
}
