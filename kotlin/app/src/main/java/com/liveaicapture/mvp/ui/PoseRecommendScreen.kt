package com.liveaicapture.mvp.ui

import android.widget.Toast
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.liveaicapture.mvp.ui.components.CamMatePage
import com.liveaicapture.mvp.ui.components.SectionCard
import com.liveaicapture.mvp.ui.features.reference.RecommendationGallery
import com.liveaicapture.mvp.ui.features.reference.EmptyRecommendationState
import com.liveaicapture.mvp.ui.features.reference.PoseDetailCard

private data class PoseSceneOption(
    val raw: String,
    val label: String,
)

private val poseScenes = listOf(
    PoseSceneOption(raw = "general", label = "通用"),
    PoseSceneOption(raw = "portrait", label = "人像"),
    PoseSceneOption(raw = "landscape", label = "风景"),
    PoseSceneOption(raw = "food", label = "美食"),
    PoseSceneOption(raw = "night", label = "夜景"),
    PoseSceneOption(raw = "pet", label = "宠物"),
    PoseSceneOption(raw = "flower", label = "花草"),
)

@Composable
fun PoseRecommendScreen(
    viewModel: MainViewModel,
    onBackToCapture: () -> Unit,
    openPostDetail: (Int) -> Unit,
    openLibrary:()->Unit = {},
) {
    val context = LocalContext.current
    val authState by viewModel.authUiState.collectAsStateWithLifecycle()
    val state by viewModel.communityUiState.collectAsStateWithLifecycle()
    var placeInput by rememberSaveable(state.recommendationPlaceTag) {
        mutableStateOf(state.recommendationPlaceTag)
    }

    LaunchedEffect(authState.authenticated) {
        if (!authState.authenticated) return@LaunchedEffect
        viewModel.refreshRecommendations()
        if (state.feed.isEmpty()) {
            viewModel.refreshCommunityFeed(reset = true)
        }
    }

    LaunchedEffect(state.errorMessage) {
        state.errorMessage?.takeIf { it.isNotBlank() }?.let { message ->
            Toast.makeText(context, message, Toast.LENGTH_SHORT).show()
            viewModel.clearCommunityError()
        }
    }

    val recommendationPosts = state.recommendations.map { it.post }.ifEmpty { state.feed.take(12) }

    CamMatePage(
        title = "拍摄参考",
        subtitle = "先找灵感，再看机位、光线与动作建议。",
        onBack = onBackToCapture,
        backText = "返回",
    ) {
        item { androidx.compose.material3.TextButton(onClick=openLibrary){Text("我的参考 · 上传图片与机位方案")} }
        item {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                OutlinedTextField(
                    value = placeInput,
                    onValueChange = {
                        placeInput = it
                        viewModel.updateRecommendationPlaceTag(it)
                    },
                    modifier = Modifier.weight(1f),
                    singleLine = true,
                    placeholder = { Text("想去哪里拍？如：海边、街角") },
                    shape = RoundedCornerShape(16.dp),
                )
                Button(
                    onClick = { viewModel.refreshRecommendations() },
                    enabled = !state.loadingRecommendations,
                ) {
                    Text("筛选")
                }
            }
        }

        item {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                poseScenes.forEach { scene ->
                    FilterChip(
                        selected = state.recommendationSceneType == scene.raw,
                        onClick = {
                            viewModel.updateRecommendationSceneType(scene.raw)
                            viewModel.refreshRecommendations()
                        },
                        label = { Text(scene.label) },
                    )
                }
            }
        }

        item {
            Text(
                text = "寻找下一张好照片",
                style = MaterialTheme.typography.titleLarge,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(top = 8.dp),
            )
        }

        item {
            when {
                state.loadingRecommendations && recommendationPosts.isEmpty() -> {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 36.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        CircularProgressIndicator()
                    }
                }

                recommendationPosts.isEmpty() -> {
                    EmptyRecommendationState()
                }

                else -> {
                    RecommendationGallery(
                        posts = recommendationPosts,
                        authHeader = state.authHeader,
                        openPostDetail = openPostDetail,
                    )
                }
            }
        }
    }
}

@Composable
fun PoseReferenceDetailScreen(
    viewModel: MainViewModel,
    postId: Int,
    onBack: () -> Unit,
) {
    val state by viewModel.communityUiState.collectAsStateWithLifecycle()
    val post = state.feed.firstOrNull { it.id == postId }
        ?: state.recommendations.firstOrNull { it.post.id == postId }?.post
    val guide = state.remakeGuide?.takeIf { it.templatePost.id == postId }

    LaunchedEffect(postId) {
        viewModel.selectPoseReferencePost(postId)
        viewModel.requestRemakeGuide(postId)
    }

    CamMatePage(
        title = "参考详情",
        subtitle = "观察画面，理解拍法，再开始创作。",
        showHeader = true,
        horizontalPadding = 16.dp,
        onBack = onBack,
    ) {
        item {
            if (post == null) {
                SectionCard {
                    Text(
                        text = "未找到图片详情",
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            } else {
                PoseDetailCard(
                    post = post,
                    authHeader = state.authHeader,
                    guide = guide,
                )
            }
        }
    }
}

