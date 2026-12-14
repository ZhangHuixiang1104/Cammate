package com.liveaicapture.mvp.ui.features

import com.liveaicapture.mvp.camera.PhotoMedia
import com.liveaicapture.mvp.data.*
import com.liveaicapture.mvp.network.CommunityApiClient
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** Shared session lifetime and state references; each feature owns only its actions. */
internal data class CommunityEnvironment(
    val community: MutableStateFlow<CommunityUiState>,
    val camera: MutableStateFlow<CameraUiState>,
    val feedback: StateFlow<FeedbackUiState>,
    val retouch: StateFlow<RetouchUiState>,
    val auth: StateFlow<AuthUiState>,
    val token: () -> String,
    val job: () -> Job,
    val scope: CoroutineScope,
    val api: CommunityApiClient,
    val media: PhotoMedia,
    val error: (String, Throwable?, String) -> Unit,
    val info: (String, String) -> Unit,
    val captureMode: (CaptureMode) -> Unit,
)
