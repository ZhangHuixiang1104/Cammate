package com.liveaicapture.mvp.ui.features

import com.liveaicapture.mvp.ui.community.pruneDeletedPost
import com.liveaicapture.mvp.ui.community.toCommunityPost
import com.liveaicapture.mvp.ui.community.toCommunityComment
import com.liveaicapture.mvp.ui.community.toCommunityRemakeGuide
import com.liveaicapture.mvp.ui.community.toCommunityRemakeAnalysis
import com.liveaicapture.mvp.data.CaptureMode
import com.liveaicapture.mvp.data.CommunityPostItem
import com.liveaicapture.mvp.data.CommunityRecommendationItem
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.Job

internal class CommunityFeature(private val env: CommunityEnvironment) {
    private var communityFeedOffset = 0
    fun reset() { communityFeedOffset = 0 }
    private fun logClientError(scope: String, throwable: Throwable?, userHint: String) = env.error(scope, throwable, userHint)
    private fun logClientInfo(scope: String, message: String) = env.info(scope, message)

    fun clearCommunityError() {
        env.community.update { it.copy(errorMessage = null) }
    }

    fun updateDirectPublishImageUri(uri: String?) {
        env.community.update {
            it.copy(
                publishImageUri = uri,
                publishSuccessPostId = null,
                errorMessage = null,
            )
        }
    }

    fun prepareDirectPublish(imageUri: String?) {
        env.community.update {
            it.copy(
                publishingDirect = false,
                publishImageUri = imageUri,
                publishPlaceTag = "",
                publishSceneType = "",
                publishCaption = "",
                publishReviewText = "",
                publishRating = null,
                publishPostType = "normal",
                publishRelayParentPostId = null,
                publishStyleTemplatePostId = null,
                publishSuccessPostId = null,
                errorMessage = null,
            )
        }
    }

    fun useLatestPhotoForDirectPublish() {
        val latest = env.camera.value.lastPhotoUri
            ?: env.feedback.value.photoUri
            ?: env.retouch.value.originalPhotoUri
        if (latest.isNullOrBlank()) {
            env.community.update { it.copy(errorMessage = "暂无最近拍摄照片，请先拍照或从相册选择") }
            return
        }
        env.community.update {
            it.copy(
                publishImageUri = latest,
                errorMessage = null,
            )
        }
    }

    fun updateDirectPublishPlaceTag(value: String) {
        env.community.update { it.copy(publishPlaceTag = value.take(48), errorMessage = null) }
    }

    fun updateDirectPublishSceneType(value: String) {
        val normalized = value.trim().lowercase()
        env.community.update { it.copy(publishSceneType = normalized, errorMessage = null) }
    }

    fun updateDirectPublishCaption(value: String) {
        env.community.update { it.copy(publishCaption = value.take(280), errorMessage = null) }
    }

    fun updateDirectPublishReviewText(value: String) {
        env.community.update { it.copy(publishReviewText = value.take(280), errorMessage = null) }
    }

    fun consumePublishSuccess() {
        env.community.update { it.copy(publishSuccessPostId = null) }
    }

    fun updateDirectPublishRating(value: Int?) {
        val normalized = value?.coerceIn(1, 5)
        env.community.update { it.copy(publishRating = normalized, errorMessage = null) }
    }

    fun startRelayFromPost(parentPostId: Int) {
        env.community.update {
            it.copy(
                publishPostType = "relay",
                publishRelayParentPostId = parentPostId,
                errorMessage = null,
            )
        }
    }

    fun resetDirectPublishToNormal() {
        env.community.update {
            it.copy(
                publishPostType = "normal",
                publishRelayParentPostId = null,
                publishStyleTemplatePostId = null,
                errorMessage = null,
            )
        }
    }

    fun usePostAsTemplate(templatePostId: Int) {
        env.community.update {
            it.copy(
                publishStyleTemplatePostId = templatePostId,
                errorMessage = null,
            )
        }
    }

    private fun directPublishSceneLabel(raw: String): String {
        return when (raw.trim().lowercase()) {
            "portrait" -> "人像"
            "landscape" -> "风景"
            "food" -> "美食"
            "night" -> "夜景"
            "pet" -> "宠物"
            "flower" -> "花草"
            "general" -> "通用"
            else -> ""
        }
    }

    fun publishDirectPost() {
        val state = env.community.value
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        if (state.publishImageUri.isNullOrBlank()) {
            env.community.update { it.copy(errorMessage = "请先选择要发布的照片") }
            return
        }
        if (state.publishPostType == "relay" && (state.publishRelayParentPostId ?: 0) <= 0) {
            env.community.update { it.copy(errorMessage = "接力发布需要先选择来源帖子") }
            return
        }
        if (state.publishingDirect) return

        env.scope.launch(env.job()) {
            val requestToken = env.token()
            env.community.update { it.copy(publishingDirect = true, errorMessage = null) }
            try {
                val imageBase64 = env.media.encodePhotoUriToBase64(state.publishImageUri)
                val publishPlaceTag = state.publishPlaceTag.trim().ifBlank {
                    directPublishSceneLabel(state.publishSceneType)
                }
                val post = if (state.publishPostType == "relay" && (state.publishRelayParentPostId ?: 0) > 0) {
                    env.api.publishRelayPost(
                        serverUrl = env.camera.value.settings.serverUrl,
                        bearerToken = requestToken,
                        imageBase64 = imageBase64,
                        placeTag = publishPlaceTag,
                        sceneType = state.publishSceneType.takeIf { it.isNotBlank() },
                        caption = state.publishCaption.trim(),
                        reviewText = state.publishReviewText.trim(),
                        rating = state.publishRating,
                        relayParentPostId = state.publishRelayParentPostId ?: 0,
                        styleTemplatePostId = state.publishStyleTemplatePostId,
                    )
                } else {
                    env.api.publishDirectPost(
                        serverUrl = env.camera.value.settings.serverUrl,
                        bearerToken = requestToken,
                        imageBase64 = imageBase64,
                        placeTag = publishPlaceTag,
                        sceneType = state.publishSceneType.takeIf { it.isNotBlank() },
                        caption = state.publishCaption.trim(),
                        reviewText = state.publishReviewText.trim(),
                        rating = state.publishRating,
                        postType = "normal",
                        relayParentPostId = null,
                        styleTemplatePostId = state.publishStyleTemplatePostId,
                    )
                }
                env.community.update {
                    it.copy(
                        publishingDirect = false,
                        publishImageUri = null,
                        publishPlaceTag = "",
                        publishSceneType = "",
                        publishCaption = "",
                        publishReviewText = "",
                        publishRating = null,
                        publishPostType = "normal",
                        publishRelayParentPostId = null,
                        publishStyleTemplatePostId = null,
                        publishSuccessPostId = post.id.takeIf { id -> id > 0 },
                        referencePostId = post.id.takeIf { id -> id > 0 } ?: it.referencePostId,
                        errorMessage = null,
                    )
                }
                refreshCommunityFeed(reset = true)
            } catch (e: Exception) {
                logClientError(
                    scope = "community.publish.direct",
                    throwable = e,
                    userHint = "社区发布失败",
                )
                env.community.update {
                    it.copy(
                        publishingDirect = false,
                        errorMessage = "发布失败，请检查网络后重试",
                    )
                }
            }
        }
    }

    fun refreshCommunityFeed(reset: Boolean = true) {
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        val previousFeed = env.community.value.feed
        if (reset) {
            communityFeedOffset = 0
            env.community.update {
                it.copy(
                    loadingFeed = true,
                    feedHasMore = true,
                    errorMessage = null,
                )
            }
        } else {
            if (!env.community.value.feedHasMore) return
            env.community.update { it.copy(loadingFeed = true, errorMessage = null) }
        }

        env.scope.launch(env.job()) {
            val requestToken = env.token()
            try {
                val currentFeed = if (reset) emptyList() else env.community.value.feed
                val result = env.api.fetchFeed(
                    serverUrl = env.camera.value.settings.serverUrl,
                    bearerToken = requestToken,
                    offset = communityFeedOffset,
                    limit = 20,
                )
                val mergedFromServer = if (reset) {
                    result.items.map { it.toCommunityPost(env.camera.value.settings.serverUrl) }
                } else {
                    val appended = result.items.map { it.toCommunityPost(env.camera.value.settings.serverUrl) }
                    (currentFeed + appended).distinctBy { it.id }
                }
                communityFeedOffset = result.nextOffset
                env.community.update {
                    it.copy(
                        loadingFeed = false,
                        feed = mergedFromServer,
                        feedHasMore = result.hasMore,
                        errorMessage = null,
                    )
                }
            } catch (e: Exception) {
                logClientError(
                    scope = "community.feed",
                    throwable = e,
                    userHint = "加载社区内容失败",
                )
                env.community.update {
                    if (reset) {
                        it.copy(
                            loadingFeed = false,
                            feed = previousFeed,
                            errorMessage = "加载社区内容失败，请下拉重试",
                        )
                    } else {
                        it.copy(
                            loadingFeed = false,
                            errorMessage = "加载社区内容失败，请稍后重试",
                        )
                    }
                }
            }
        }
    }

    fun updateRecommendationPlaceTag(value: String) {
        env.community.update { it.copy(recommendationPlaceTag = value.take(48)) }
    }

    fun updateRecommendationSceneType(value: String) {
        val scene = value.trim().lowercase().ifBlank { "general" }
        env.community.update { it.copy(recommendationSceneType = scene) }
    }

    fun refreshRecommendations() {
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        // V1 仅支持地点 + 场景类型维度推荐。
        // 姿势（pose）维度留到后续版本，不在本次请求参数内。
        val snapshot = env.community.value
        env.community.update { it.copy(loadingRecommendations = true, errorMessage = null) }
        env.scope.launch(env.job()) {
            val requestToken = env.token()
            try {
                val items = env.api.fetchRecommendations(
                    serverUrl = env.camera.value.settings.serverUrl,
                    bearerToken = requestToken,
                    placeTag = snapshot.recommendationPlaceTag,
                    sceneType = snapshot.recommendationSceneType,
                    limit = 12,
                )
                env.community.update {
                    it.copy(
                        loadingRecommendations = false,
                        recommendations = items.map { item ->
                            CommunityRecommendationItem(
                                post = item.post.toCommunityPost(env.camera.value.settings.serverUrl),
                                score = item.score,
                                reason = item.reason,
                            )
                        },
                        errorMessage = null,
                    )
                }
            } catch (e: Exception) {
                logClientError(
                    scope = "community.recommendations",
                    throwable = e,
                    userHint = "推荐加载失败",
                )
                env.community.update {
                    it.copy(
                        loadingRecommendations = false,
                        errorMessage = "推荐加载失败，请稍后重试",
                    )
                }
            }
        }
    }

    fun togglePostLike(post: CommunityPostItem) {
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        val postId = post.id
        if (env.community.value.likingPostIds.contains(postId)) return

        env.community.update {
            it.copy(likingPostIds = it.likingPostIds + postId, errorMessage = null)
        }
        env.scope.launch(env.job()) {
            val requestToken = env.token()
            try {
                val liked = if (post.likedByMe) {
                    env.api.unlikePost(
                        serverUrl = env.camera.value.settings.serverUrl,
                        bearerToken = requestToken,
                        postId = postId,
                    )
                } else {
                    env.api.likePost(
                        serverUrl = env.camera.value.settings.serverUrl,
                        bearerToken = requestToken,
                        postId = postId,
                    )
                }
                env.community.update { state ->
                    state.copy(
                        likingPostIds = state.likingPostIds - postId,
                        feed = state.feed.map { item ->
                            if (item.id != postId) item else item.copy(
                                likedByMe = liked.liked,
                                likeCount = liked.likeCount.coerceAtLeast(0),
                            )
                        },
                        recommendations = state.recommendations.map { rec ->
                            if (rec.post.id != postId) rec else rec.copy(
                                post = rec.post.copy(
                                    likedByMe = liked.liked,
                                    likeCount = liked.likeCount.coerceAtLeast(0),
                                ),
                            )
                        },
                        errorMessage = null,
                    )
                }
            } catch (e: Exception) {
                logClientError(
                    scope = "community.like.toggle",
                    throwable = e,
                    userHint = "互动失败",
                )
                env.community.update {
                    it.copy(
                        likingPostIds = it.likingPostIds - postId,
                        errorMessage = "点赞操作失败，请稍后重试",
                    )
                }
            }
        }
    }

    fun updateCommentDraft(postId: Int, value: String) {
        env.community.update {
            it.copy(
                commentDraftByPost = it.commentDraftByPost + (postId to value.take(280)),
                errorMessage = null,
            )
        }
    }

    fun loadComments(postId: Int) {
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        env.community.update { it.copy(loadingCommentsPostId = postId, errorMessage = null) }
        env.scope.launch(env.job()) {
            val requestToken = env.token()
            try {
                val comments = env.api.fetchComments(
                    serverUrl = env.camera.value.settings.serverUrl,
                    bearerToken = requestToken,
                    postId = postId,
                ).map { it.toCommunityComment() }
                env.community.update {
                    it.copy(
                        loadingCommentsPostId = null,
                        commentsByPost = it.commentsByPost + (postId to comments),
                        errorMessage = null,
                    )
                }
            } catch (e: Exception) {
                logClientError(
                    scope = "community.comments.load",
                    throwable = e,
                    userHint = "评论加载失败",
                )
                env.community.update {
                    it.copy(
                        loadingCommentsPostId = null,
                        errorMessage = "评论加载失败，请稍后重试",
                    )
                }
            }
        }
    }

    fun submitComment(postId: Int) {
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        val text = env.community.value.commentDraftByPost[postId]?.trim().orEmpty()
        if (text.isBlank()) {
            env.community.update { it.copy(errorMessage = "请输入评论内容") }
            return
        }
        env.scope.launch(env.job()) {
            val requestToken = env.token()
            try {
                val comment = env.api.addComment(
                    serverUrl = env.camera.value.settings.serverUrl,
                    bearerToken = requestToken,
                    postId = postId,
                    text = text,
                ).toCommunityComment()
                env.community.update { state ->
                    val currentComments = state.commentsByPost[postId].orEmpty()
                    val updatedComments = listOf(comment) + currentComments
                    state.copy(
                        commentsByPost = state.commentsByPost + (postId to updatedComments),
                        commentDraftByPost = state.commentDraftByPost + (postId to ""),
                        feed = state.feed.map { post ->
                            if (post.id != postId) post else post.copy(commentCount = post.commentCount + 1)
                        },
                        recommendations = state.recommendations.map { rec ->
                            if (rec.post.id != postId) rec else rec.copy(
                                post = rec.post.copy(commentCount = rec.post.commentCount + 1),
                            )
                        },
                        errorMessage = null,
                    )
                }
            } catch (e: Exception) {
                logClientError(
                    scope = "community.comments.add",
                    throwable = e,
                    userHint = "评论发送失败",
                )
                env.community.update { it.copy(errorMessage = "评论发送失败，请稍后重试") }
            }
        }
    }

    fun deleteComment(postId: Int, commentId: Int) {
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        env.scope.launch(env.job()) {
            val requestToken = env.token()
            try {
                env.api.deleteComment(
                    serverUrl = env.camera.value.settings.serverUrl,
                    bearerToken = requestToken,
                    commentId = commentId,
                )
                env.community.update { state ->
                    val currentComments = state.commentsByPost[postId].orEmpty()
                    val updated = currentComments.filterNot { it.id == commentId }
                    val delta = 1
                    state.copy(
                        commentsByPost = state.commentsByPost + (postId to updated),
                        feed = state.feed.map { post ->
                            if (post.id != postId) post else post.copy(
                                commentCount = (post.commentCount - delta).coerceAtLeast(0),
                            )
                        },
                        recommendations = state.recommendations.map { rec ->
                            if (rec.post.id != postId) rec else rec.copy(
                                post = rec.post.copy(
                                    commentCount = (rec.post.commentCount - delta).coerceAtLeast(0),
                                ),
                            )
                        },
                        errorMessage = null,
                    )
                }
            } catch (e: Exception) {
                logClientError(
                    scope = "community.comments.delete",
                    throwable = e,
                    userHint = "评论删除失败",
                )
                env.community.update { it.copy(errorMessage = "评论删除失败，请稍后重试") }
            }
        }
    }

    fun deletePost(postId: Int) {
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "璇峰厛鐧诲綍") }
            return
        }
        if (env.community.value.deletingPostIds.contains(postId)) return

        env.community.update {
            it.copy(
                deletingPostIds = it.deletingPostIds + postId,
                errorMessage = null,
            )
        }
        env.scope.launch(env.job()) {
            val requestToken = env.token()
            try {
                env.api.deletePost(
                    serverUrl = env.camera.value.settings.serverUrl,
                    bearerToken = requestToken,
                    postId = postId,
                )
                env.community.update { state ->
                    pruneDeletedPost(state, postId).copy(
                        deletingPostIds = state.deletingPostIds - postId,
                        errorMessage = null,
                    )
                }
                refreshCommunityFeed(reset = true)
            } catch (e: Exception) {
                logClientError(
                    scope = "community.posts.delete",
                    throwable = e,
                    userHint = "帖子删除失败",
                )
                env.community.update {
                    it.copy(
                        deletingPostIds = it.deletingPostIds - postId,
                        errorMessage = "帖子删除失败，请稍后重试",
                    )
                }
            }
        }
    }

    fun requestRemakeGuide(templatePostId: Int) {
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        env.community.update {
            it.copy(
                remakeLoading = true,
                remakeAnalysis = null,
                errorMessage = null,
            )
        }
        env.scope.launch(env.job()) {
            val requestToken = env.token()
            try {
                val guide = env.api.fetchRemakeGuide(
                    serverUrl = env.camera.value.settings.serverUrl,
                    bearerToken = requestToken,
                    templatePostId = templatePostId,
                ).toCommunityRemakeGuide(env.camera.value.settings.serverUrl)
                env.community.update {
                    it.copy(
                        remakeLoading = false,
                        remakeGuide = guide,
                        errorMessage = null,
                    )
                }
            } catch (e: Exception) {
                logClientError(
                    scope = "community.remake.guide",
                    throwable = e,
                    userHint = "同款复刻指引获取失败",
                )
                env.community.update {
                    it.copy(
                        remakeLoading = false,
                        errorMessage = "同款复刻指引获取失败，请稍后重试",
                    )
                }
            }
        }
    }

    fun applyRemakeGuideToCamera() {
        val guide = env.community.value.remakeGuide ?: return
        env.camera.update {
            it.copy(
                statusText = "同款复刻已加载：${guide.cameraHint}",
                tipText = guide.poseHint.ifBlank { guide.shotScript.firstOrNull() ?: it.tipText },
                remakeTemplatePostId = guide.templatePost.id,
                remakeTemplateSceneType = guide.templatePost.sceneType,
                remakeCameraHint = guide.cameraHint,
                remakePoseHint = guide.poseHint,
                remakeFramingHint = guide.framingHint,
                remakeTimingHint = guide.timingHint,
                remakeAlignmentChecks = guide.alignmentChecks,
            )
        }
        val recommendedMode = when (guide.templatePost.sceneType.lowercase()) {
            "portrait" -> CaptureMode.PORTRAIT
            "food" -> CaptureMode.FOOD
            else -> CaptureMode.GENERAL
        }
        env.captureMode(recommendedMode)
    }

    fun selectCommunityReferencePost(postId: Int?) {
        env.community.update {
            it.copy(
                referencePostId = postId,
                referenceImageUri = if (postId != null) null else it.referenceImageUri,
                remakeGuide = null,
                remakeAnalysis = null,
                errorMessage = null,
            )
        }
    }

    fun analyzeLatestPhotoForRemake() {
        val state = env.community.value
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        val guide = state.remakeGuide
        if (guide == null) {
            env.community.update { it.copy(errorMessage = "请先选择参考图并生成姿势推荐") }
            return
        }
        val latestPhotoUri = env.camera.value.lastPhotoUri
        if (latestPhotoUri.isNullOrBlank()) {
            env.community.update { it.copy(errorMessage = "请先完成一张拍摄，再做姿势比对") }
            return
        }
        if (state.remakeAnalyzing) return

        env.scope.launch(env.job()) {
            val requestToken = env.token()
            env.community.update {
                it.copy(
                    remakeAnalyzing = true,
                    remakeAnalysis = null,
                    errorMessage = null,
                )
            }
            try {
                val candidateBase64 = env.media.encodePhotoUriToBase64(latestPhotoUri)
                val result = env.api.analyzeRemake(
                    serverUrl = env.camera.value.settings.serverUrl,
                    bearerToken = requestToken,
                    templatePostId = guide.templatePost.id,
                    candidateImageBase64 = candidateBase64,
                ).toCommunityRemakeAnalysis()
                env.community.update {
                    it.copy(
                        remakeAnalyzing = false,
                        remakeAnalysis = result,
                        errorMessage = null,
                    )
                }
            } catch (e: Exception) {
                logClientError(
                    scope = "community.remake.analyze",
                    throwable = e,
                    userHint = "姿势分析失败",
                )
                env.community.update {
                    it.copy(
                        remakeAnalyzing = false,
                        errorMessage = "姿势分析失败，请稍后重试",
                    )
                }
            }
        }
    }

}
