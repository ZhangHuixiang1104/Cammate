package com.liveaicapture.mvp.network

// Transport models shared by the community API and UI mappers.

data class CommunityRelayParentDto(
    val id: Int,
    val userNickname: String,
    val placeTag: String,
    val sceneType: String,
    val imageUrl: String,
)

data class CommunityPostDto(
    val id: Int,
    val userId: Int,
    val userNickname: String,
    val feedbackId: Int?,
    val imageUrl: String,
    val sceneType: String,
    val placeTag: String,
    val rating: Int,
    val reviewText: String,
    val caption: String,
    val postType: String,
    val sourceType: String,
    val likeCount: Int,
    val commentCount: Int,
    val likedByMe: Boolean,
    val styleTemplatePostId: Int?,
    val relayParentSummary: CommunityRelayParentDto?,
    val createdAt: Long,
    val imageWidth: Int? = null,
    val imageHeight: Int? = null,
)

data class CommunityCommentDto(
    val id: Int,
    val postId: Int,
    val userId: Int,
    val userNickname: String,
    val text: String,
    val createdAt: Long,
    val canDelete: Boolean,
)

data class CommunityLikeResult(
    val postId: Int,
    val liked: Boolean,
    val likeCount: Int,
)

data class CommunityRemakeGuideDto(
    val templatePost: CommunityPostDto,
    val shotScript: List<String>,
    val cameraHint: String,
    val poseHint: String,
    val framingHint: String,
    val timingHint: String,
    val alignmentChecks: List<String>,
    val implementationStatus: String,
    val placeholderNotes: List<String>,
)

data class CommunityRemakeAnalysisDto(
    val templatePostId: Int,
    val poseScore: Float,
    val framingScore: Float,
    val alignmentScore: Float,
    val mismatchHints: List<String>,
    val implementationStatus: String,
    val placeholderNotes: List<String>,
)

data class CommunityRecommendationDto(
    val post: CommunityPostDto,
    val score: Float,
    val reason: String,
)

data class CommunityFeedResult(
    val items: List<CommunityPostDto>,
    val nextOffset: Int,
    val hasMore: Boolean,
)

data class CommunityComposeResult(
    val imageBase64: String,
    val provider: String,
    val model: String,
    val implementationStatus: String,
    val compareInputBase64: String?,
    val placeholderNotes: List<String>,
    val requestId: String,
)

data class CommunityCreativeJobDto(
    val jobId: Int,
    val jobType: String,
    val status: String,
    val progress: Int,
    val priority: Int,
    val retryCount: Int,
    val maxRetries: Int,
    val nextRetryAt: Long?,
    val startedAt: Long?,
    val heartbeatAt: Long?,
    val leaseExpiresAt: Long?,
    val cancelReason: String,
    val implementationStatus: String,
    val provider: String,
    val model: String,
    val composedImageBase64: String?,
    val compareInputBase64: String?,
    val placeholderNotes: List<String>,
    val errorMessage: String,
    val requestId: String,
    val createdAt: Long,
    val updatedAt: Long,
    val finishedAt: Long?,
    val errorCode: String = "",
)
