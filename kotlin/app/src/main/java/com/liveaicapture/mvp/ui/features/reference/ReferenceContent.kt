package com.liveaicapture.mvp.ui.features.reference

import android.content.Context
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import com.liveaicapture.mvp.ui.theme.CamBorder
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.liveaicapture.mvp.ui.components.PostPhoto as AsyncImage
import coil.request.ImageRequest
import com.liveaicapture.mvp.data.CommunityPostItem
import com.liveaicapture.mvp.data.CommunityRemakeGuide
import okhttp3.Headers
import com.liveaicapture.mvp.ui.support.postPreviewUrl
import com.liveaicapture.mvp.ui.support.scopedImageKey

@Composable
internal fun RecommendationGallery(
    posts: List<CommunityPostItem>,
    authHeader: String,
    openPostDetail: (Int) -> Unit,
) {
    LazyRow(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(14.dp),
        contentPadding = PaddingValues(end = 12.dp),
    ) {
        items(posts, key = { it.id }) { post ->
            PoseGalleryCard(post, authHeader, onClick = { openPostDetail(post.id) })
        }
    }
}

@Composable
internal fun EmptyRecommendationState() {
    Surface(
        shape = RoundedCornerShape(26.dp),
        color = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.6f),
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 18.dp, vertical = 26.dp),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                text = "暂无推荐图片，先换个场景标签试试",
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
private fun PoseGalleryCard(
    post: CommunityPostItem,
    authHeader: String,
    onClick: () -> Unit,
) {
    val context = LocalContext.current
    val request = rememberPosePostRequest(
        context = context,
        imageUrl = post.imageUrl,
        authHeader = authHeader,
    )

    Card(
        onClick = onClick,
        modifier = Modifier.width(280.dp),
        shape = RoundedCornerShape(20.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        border = BorderStroke(1.dp, CamBorder),
        elevation = CardDefaults.cardElevation(defaultElevation = 0.dp),
    ) {
        AsyncImage(
            model = request,
            contentDescription = post.caption.ifBlank { "拍摄参考作品" },
            modifier = Modifier.fillMaxWidth().aspectRatio(com.liveaicapture.mvp.ui.components.photoAspect(post.imageWidth, post.imageHeight)),
            contentScale = ContentScale.Fit,
        )
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(poseSceneLabel(post.sceneType) + " / " + post.placeTag.ifBlank { "灵感精选" },
                style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
            Text(post.caption.ifBlank { "发现适合你的拍摄灵感" }, style = MaterialTheme.typography.titleMedium,
                maxLines = 2, overflow = TextOverflow.Ellipsis)
            Text("${post.userNickname} · ${post.likeCount} 人喜欢", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            HorizontalDivider(color = CamBorder)
            Text("查看机位与拍摄建议  →", style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.primary, modifier = Modifier.padding(vertical = 4.dp))
        }
    }
}

@Composable
internal fun PoseDetailCard(
    post: CommunityPostItem,
    authHeader: String,
    guide: CommunityRemakeGuide?,
) {
    var imageRatio by remember(post.imageUrl) { mutableFloatStateOf(4f / 3f) }
    val context = LocalContext.current
    val request = rememberPosePostRequest(
        context = context,
        imageUrl = post.imageUrl,
        authHeader = authHeader,
        preview = false,
        onImageRatio = { imageRatio = it },
    )

    Column(verticalArrangement = Arrangement.spacedBy(20.dp)) {
        AsyncImage(
            model = request,
            contentDescription = "pose-detail-${post.id}",
            modifier = Modifier
                .fillMaxWidth()
                .aspectRatio(imageRatio)
                .clip(RoundedCornerShape(24.dp)),
            contentScale = ContentScale.Fit,
        )
        Text("跟着参考，找到自己的画面", style = MaterialTheme.typography.titleLarge)
        PoseDetailItem("场景", poseSceneLabel(post.sceneType))
        PoseDetailItem("地点标签", post.placeTag.ifBlank { "未填写" })
        if (post.caption.isNotBlank()) {
            PoseDetailItem("图片说明", post.caption)
        }
        PoseDetailItem(
            "角度机位",
            poseCameraGuideText(post = post, guide = guide),
        )
        guide?.poseHint?.takeIf { it.isNotBlank() }?.let {
            PoseDetailItem("动作姿势", it)
        }
        guide?.timingHint?.takeIf { it.isNotBlank() }?.let {
            PoseDetailItem("拍摄时机", it)
        }
        if (post.reviewText.isNotBlank()) {
            PoseDetailItem("详细推荐", post.reviewText)
        }
        guide?.alignmentChecks
            ?.filter { it.isNotBlank() }
            ?.takeIf { it.isNotEmpty() }
            ?.let {
                PoseDetailItem("对齐检查", it.joinToString("\n"))
            }
    }
}

private fun poseCameraGuideText(
    post: CommunityPostItem,
    guide: CommunityRemakeGuide?,
): String {
    val parts = buildList {
        guide?.cameraHint?.takeIf { it.isNotBlank() }?.let { add(it) }
        guide?.framingHint?.takeIf { it.isNotBlank() }?.let { add(it) }
    }
    val fallbackParts = if (parts.isEmpty() && post.reviewText.isNotBlank()) {
        listOf(post.reviewText)
    } else {
        parts
    }
    return fallbackParts.joinToString("\n").ifBlank { "暂未生成角度机位建议" }
}

@Composable
private fun PoseDetailItem(
    label: String,
    value: String,
) {
    Column(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(
            text = label,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.labelLarge,
        )
        Text(
            text = value,
            color = MaterialTheme.colorScheme.onSurface,
            style = MaterialTheme.typography.bodyLarge,
        )
    }
}

@Composable
private fun rememberPosePostRequest(
    context: Context,
    imageUrl: String,
    authHeader: String,
    preview: Boolean = true,
    onImageRatio: ((Float) -> Unit)? = null,
): ImageRequest {
    val currentOnRatio by rememberUpdatedState(onImageRatio)
    return remember(context, imageUrl, authHeader, preview) { ImageRequest.Builder(context)
        .data((if (preview) postPreviewUrl(imageUrl) else imageUrl))
        .memoryCacheKey(scopedImageKey((if (preview) postPreviewUrl(imageUrl) else imageUrl), authHeader))
        .diskCacheKey(scopedImageKey((if (preview) postPreviewUrl(imageUrl) else imageUrl), authHeader))
        .crossfade(true)
        .listener(onSuccess = { _, result ->
            val width = result.drawable.intrinsicWidth
            val height = result.drawable.intrinsicHeight
            if (width > 0 && height > 0) currentOnRatio?.invoke((width.toFloat() / height).coerceIn(.4f, 2.5f))
        })
        .headers(
            Headers.Builder().apply {
                if (authHeader.isNotBlank()) {
                    add("Authorization", authHeader)
                }
            }.build(),
        )
        .build() }
}

private fun poseSceneLabel(raw: String): String = when (raw.lowercase()) {
    "portrait" -> "人像"; "landscape" -> "风景"; "food" -> "美食"; "night" -> "夜景"
    "pet" -> "宠物"; "flower" -> "花草"; else -> "通用"
}
