package com.liveaicapture.mvp.ui.community

import com.liveaicapture.mvp.data.CommunityUiState
import com.liveaicapture.mvp.data.CommunityPostItem
import com.liveaicapture.mvp.data.CommunityRelayParentItem
import com.liveaicapture.mvp.data.CommunityCommentItem
import com.liveaicapture.mvp.data.CommunityRemakeGuide
import com.liveaicapture.mvp.data.CommunityRemakeAnalysis
import com.liveaicapture.mvp.network.CommunityPostDto
import com.liveaicapture.mvp.network.CommunityCommentDto
import com.liveaicapture.mvp.network.CommunityRemakeGuideDto
import com.liveaicapture.mvp.network.CommunityRemakeAnalysisDto

internal fun pruneDeletedPost(state: CommunityUiState, postId: Int): CommunityUiState {
    return state.copy(
        feed = state.feed.filterNot { it.id == postId },
        recommendations = state.recommendations.filterNot { it.post.id == postId },
        commentsByPost = state.commentsByPost - postId,
        commentDraftByPost = state.commentDraftByPost - postId,
        referencePostId = state.referencePostId.takeUnless { it == postId },
        publishRelayParentPostId = state.publishRelayParentPostId.takeUnless { it == postId },
        publishStyleTemplatePostId = state.publishStyleTemplatePostId.takeUnless { it == postId },
        publishSuccessPostId = state.publishSuccessPostId.takeUnless { it == postId },
        remakeGuide = state.remakeGuide.takeUnless { it?.templatePost?.id == postId },
        remakeAnalysis = state.remakeAnalysis.takeUnless { it?.templatePostId == postId },
    )
}

internal fun CommunityPostDto.toCommunityPost(serverUrl: String): CommunityPostItem {
    val relaySummary = relayParentSummary?.let { relay ->
        CommunityRelayParentItem(
            id = relay.id,
            userNickname = relay.userNickname,
            placeTag = relay.placeTag,
            sceneType = relay.sceneType,
            imageUrl = buildAbsoluteImageUrl(serverUrl = serverUrl, imagePath = relay.imageUrl),
        )
    }
    return CommunityPostItem(
        id = id,
        userId = userId,
        userNickname = userNickname,
        feedbackId = feedbackId,
        imageUrl = buildAbsoluteImageUrl(serverUrl = serverUrl, imagePath = imageUrl),
        sceneType = sceneType,
        placeTag = placeTag,
        rating = rating.coerceIn(0, 5),
        reviewText = reviewText,
        caption = caption,
        postType = postType,
        sourceType = sourceType,
        likeCount = likeCount.coerceAtLeast(0),
        commentCount = commentCount.coerceAtLeast(0),
        likedByMe = likedByMe,
        styleTemplatePostId = styleTemplatePostId,
        relayParentSummary = relaySummary,
        createdAt = createdAt,
        imageWidth = imageWidth,
        imageHeight = imageHeight,
    )
}

internal fun CommunityCommentDto.toCommunityComment(): CommunityCommentItem {
    return CommunityCommentItem(
        id = id,
        postId = postId,
        userId = userId,
        userNickname = userNickname,
        text = text,
        createdAt = createdAt,
        canDelete = canDelete,
    )
}

internal fun CommunityRemakeGuideDto.toCommunityRemakeGuide(serverUrl: String): CommunityRemakeGuide {
    return CommunityRemakeGuide(
        templatePost = templatePost.toCommunityPost(serverUrl = serverUrl),
        shotScript = shotScript,
        cameraHint = cameraHint,
        poseHint = poseHint,
        framingHint = framingHint,
        timingHint = timingHint,
        alignmentChecks = alignmentChecks,
        implementationStatus = implementationStatus,
        placeholderNotes = placeholderNotes,
    )
}

internal fun CommunityRemakeAnalysisDto.toCommunityRemakeAnalysis(): CommunityRemakeAnalysis {
    return CommunityRemakeAnalysis(
        templatePostId = templatePostId,
        poseScore = poseScore.coerceIn(0f, 1f),
        framingScore = framingScore.coerceIn(0f, 1f),
        alignmentScore = alignmentScore.coerceIn(0f, 1f),
        mismatchHints = mismatchHints,
        implementationStatus = implementationStatus,
        placeholderNotes = placeholderNotes,
    )
}

internal fun buildAbsoluteImageUrl(serverUrl: String, imagePath: String): String {
    val trimmed = imagePath.trim()
    if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) return trimmed
    val prefix = serverUrl.trimEnd('/')
    val suffix = if (trimmed.startsWith("/")) trimmed else "/$trimmed"
    return prefix + suffix
}
