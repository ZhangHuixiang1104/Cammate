package com.liveaicapture.mvp.ui

import com.liveaicapture.mvp.ui.community.pruneDeletedPost
import com.liveaicapture.mvp.ui.community.toCommunityPost
import com.liveaicapture.mvp.ui.community.toCommunityComment
import com.liveaicapture.mvp.ui.community.toCommunityRemakeGuide
import com.liveaicapture.mvp.ui.community.toCommunityRemakeAnalysis

import com.liveaicapture.mvp.ui.support.userFriendlyAuthError
import com.liveaicapture.mvp.ui.support.userFriendlyRetouchError
import com.liveaicapture.mvp.ui.support.extractRequestId

import com.liveaicapture.mvp.ui.preview.computeRotatedAspectRatio
import com.liveaicapture.mvp.ui.preview.blendOffset
import com.liveaicapture.mvp.ui.preview.blendRect
import com.liveaicapture.mvp.ui.preview.offsetDistance
import com.liveaicapture.mvp.ui.preview.rectArea
import com.liveaicapture.mvp.ui.preview.buildMoveHintText
import com.liveaicapture.mvp.ui.preview.thirdsCornerLabel

import android.app.Application
import android.util.Base64
import androidx.camera.core.ImageProxy
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.liveaicapture.mvp.camera.FrameEncoder
import com.liveaicapture.mvp.camera.PhotoMedia
import com.liveaicapture.mvp.data.AnalyzeEvent
import com.liveaicapture.mvp.data.AppSettings
import com.liveaicapture.mvp.data.AuthUser
import com.liveaicapture.mvp.data.AuthUiState
import com.liveaicapture.mvp.data.CameraUiState
import com.liveaicapture.mvp.data.CaptureMode
import com.liveaicapture.mvp.data.CommunityPostItem
import com.liveaicapture.mvp.data.CommunityRecommendationItem
import com.liveaicapture.mvp.data.CommunityUiState
import com.liveaicapture.mvp.data.FeedbackUiState
import com.liveaicapture.mvp.data.GuideProvider
import com.liveaicapture.mvp.data.RetouchMode
import com.liveaicapture.mvp.data.RetouchPreset
import com.liveaicapture.mvp.data.RetouchUiState
import com.liveaicapture.mvp.data.SceneType
import com.liveaicapture.mvp.data.SessionRepository
import com.liveaicapture.mvp.data.SettingsRepository
import com.liveaicapture.mvp.log.AppLog
import com.liveaicapture.mvp.network.AnalyzeApiClient
import com.liveaicapture.mvp.network.AuthApiClient
import com.liveaicapture.mvp.network.CommunityApiClient
import com.liveaicapture.mvp.network.FeedbackApiClient
import com.liveaicapture.mvp.network.RetouchApiClient
import com.liveaicapture.mvp.network.SceneApiClient
import com.liveaicapture.mvp.network.SceneDetectResult
import com.liveaicapture.mvp.tts.TtsSpeaker
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.delay
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject

class MainViewModel(application: Application) : AndroidViewModel(application) {
    companion object {
        private const val TAG = "CamMate"
        private const val COMMUNITY_AUTO_COMPOSE_STRENGTH = 0.92f
        private const val UI_STABILITY_PUBLISH_INTERVAL_MS = 320L
        private const val STABLE_SCENE_DETECT_INTERVAL_MS = 900L
        private const val UNSTABLE_SCENE_DETECT_INTERVAL_MS = 1_400L
        private const val MIN_UNSTABLE_SCENE_DETECT_INTERVAL_MS = 650L
        private const val SCENE_SWITCH_BOOST_WINDOW_MS = 2_200L
        private const val SCENE_SWITCH_BOOST_INTERVAL_MS = 500L
        private const val GENERAL_SUBJECT_MIN_CONFIDENCE = 0.54f
        private const val GENERAL_SUBJECT_MIN_AREA = 0.022f
        private const val GLOBAL_SUBJECT_MIN_AREA = 0.010f
    }

    private val communityEnvironment by lazy {
        com.liveaicapture.mvp.ui.features.CommunityEnvironment(
            _communityUiState, _uiState, _feedbackUiState, _retouchUiState, _authUiState,
            { bearerToken }, { sessionJob }, viewModelScope, communityApiClient, photoMedia,
            { area, error, hint -> logClientError(area, error, hint) },
            { area, message -> logClientInfo(area, message) },
            { mode -> updateCaptureMode(mode) },
        )
    }
    private val communityFeature by lazy { com.liveaicapture.mvp.ui.features.CommunityFeature(communityEnvironment) }
    private val creationFeature by lazy { com.liveaicapture.mvp.ui.features.CreationFeature(communityEnvironment) }

    private val cameraAnalysis by lazy {
        com.liveaicapture.mvp.ui.features.camera.CameraAnalysisController(
            application,viewModelScope,_uiState,_authUiState,settingsRepository,
            {bearerToken},{sessionJob},{sessionGeneration},
            {area,error,hint->logClientError(area,error,hint)},{area,message->logClientInfo(area,message)})
    }

    private val photoMedia = PhotoMedia(application)
    private val settingsRepository = SettingsRepository(application)
    private val sessionRepository = SessionRepository(application)
    private val authApiClient = AuthApiClient(avatarDirectory = java.io.File(application.cacheDir, "profile-avatars"))
    private val profileRepository = com.liveaicapture.mvp.data.ProfileRepository(application, authApiClient)
    private val feedbackApiClient = FeedbackApiClient()
    private val retouchApiClient = RetouchApiClient()
    private val communityApiClient = CommunityApiClient()
    private val appLogger = AppLog.get(application)

    private val _uiState = MutableStateFlow(CameraUiState())
    val uiState: StateFlow<CameraUiState> = _uiState.asStateFlow()

    private val _authUiState = MutableStateFlow(AuthUiState())
    val authUiState: StateFlow<AuthUiState> = _authUiState.asStateFlow()

    private val _retouchUiState = MutableStateFlow(RetouchUiState())
    val retouchUiState: StateFlow<RetouchUiState> = _retouchUiState.asStateFlow()

    private val _feedbackUiState = MutableStateFlow(FeedbackUiState())
    val feedbackUiState: StateFlow<FeedbackUiState> = _feedbackUiState.asStateFlow()

    private val _communityUiState = MutableStateFlow(CommunityUiState())
    val communityUiState: StateFlow<CommunityUiState> = _communityUiState.asStateFlow()

    @Volatile private var sessionJob = SupervisorJob(viewModelScope.coroutineContext[Job])
    @Volatile private var sessionGeneration = 0L
    private var photoGeneration = 0L
    private var retouchJob: Job? = null

    @Volatile private var bearerToken: String = ""

    init {
        observeSettings()
        bootstrapSession()
    }

    private fun observeSettings() {
        viewModelScope.launch {
            settingsRepository.settingsFlow.collect { settings ->
                _uiState.update {
                    it.copy(
                        settings = settings,
                        statusText = statusByProvider(settings.guideProvider, it.aiEnabled),
                    )
                }
            }
        }
    }

    private fun bootstrapSession() {
        viewModelScope.launch(sessionJob) {
            _authUiState.update { it.copy(checkingSession = true, errorMessage = null) }

            val session = sessionRepository.readSession()
            val initialSettings = settingsRepository.settingsFlow.first()
            _uiState.update { it.copy(settings = initialSettings) }
            val nowSec = System.currentTimeMillis() / 1000L
            if (!session.isAvailable || session.expiresAtEpochSec <= nowSec) {
                sessionRepository.clearSession()
                bearerToken = ""
                syncCommunityAuthHeader()
                _authUiState.value = AuthUiState(
                    checkingSession = false,
                    authenticated = false,
                    user = null,
                    errorMessage = null,
                )
                return@launch
            }

            bearerToken = session.bearerToken
            syncCommunityAuthHeader()
            try {
                val user = mergeSessionProfile(
                    remoteUser = authApiClient.me(_uiState.value.settings.serverUrl, bearerToken),
                    session = session,
                )
                _authUiState.value = AuthUiState(
                    checkingSession = false,
                    authenticated = true,
                    user = user,
                    errorMessage = null,
                )
            } catch (e: Exception) {
                logClientError(
                    scope = "auth.bootstrapSession.me",
                    throwable = e,
                    userHint = "会话校验失败，已清理本地登录态",
                )
                sessionRepository.clearSession()
                bearerToken = ""
                syncCommunityAuthHeader()
                _authUiState.value = AuthUiState(
                    checkingSession = false,
                    authenticated = false,
                    user = null,
                    errorMessage = null,
                )
            }
        }
    }

    fun clearAuthError() {
        _authUiState.update { it.copy(errorMessage = null) }
    }

    fun updateProfileNickname(value: String) {
        val normalized = value.trim().take(32)
        if (normalized.isNotBlank()) updateRemoteProfile { server, token -> profileRepository.update(server, token, nickname = normalized) }
    }

    fun updateProfileBio(value: String) {
        updateRemoteProfile { server, token -> profileRepository.update(server, token, bio = value.trim().take(80)) }
    }

    fun updateProfileAvatarUri(uri: String?) {
        updateRemoteProfile { server, token -> profileRepository.avatar(server, token, uri) }
    }

    private fun updateRemoteProfile(operation: suspend (String, String) -> AuthUser) {
        val token = bearerToken
        val generation = sessionGeneration
        if (token.isBlank()) return
        viewModelScope.launch(sessionJob) {
            try {
                val profile = operation(_uiState.value.settings.serverUrl, token)
                currentCoroutineContext().ensureActive()
                if (generation != sessionGeneration || token != bearerToken) return@launch
                persistProfile(profile)
                refreshCommunityFeed(reset = true)
            } catch (ce: CancellationException) { throw ce }
            catch (error: Exception) {
                _authUiState.update { it.copy(errorMessage = "资料未保存，请检查网络后重试") }
            }
        }
    }

    fun login(email: String, password: String) {
        viewModelScope.launch(sessionJob) {
            logClientInfo("auth.login", "start email=$email")
            _authUiState.update { it.copy(loading = true, errorMessage = null) }
            try {
                val result = authApiClient.login(
                    serverUrl = _uiState.value.settings.serverUrl,
                    email = email,
                    password = password,
                )
                bearerToken = result.bearerToken
                syncCommunityAuthHeader()
                sessionRepository.saveSession(result.bearerToken, result.expiresInSec, result.user)
                _authUiState.value = AuthUiState(
                    checkingSession = false,
                    authenticated = true,
                    loading = false,
                    user = result.user,
                    errorMessage = null,
                )
                logClientInfo("auth.login", "success user=${result.user.id}")
            } catch (e: Exception) {
                logClientError(
                    scope = "auth.login",
                    throwable = e,
                    userHint = "登录失败",
                )
                _authUiState.update {
                    it.copy(
                        loading = false,
                        authenticated = false,
                        user = null,
                        errorMessage = userFriendlyAuthError(e, action = "login"),
                    )
                }
            }
        }
    }

    fun register(email: String, password: String, nickname: String) {
        viewModelScope.launch(sessionJob) {
            logClientInfo("auth.register", "start email=$email")
            _authUiState.update { it.copy(loading = true, errorMessage = null) }
            try {
                val result = authApiClient.register(
                    serverUrl = _uiState.value.settings.serverUrl,
                    email = email,
                    password = password,
                    nickname = nickname,
                )
                bearerToken = result.bearerToken
                syncCommunityAuthHeader()
                sessionRepository.saveSession(result.bearerToken, result.expiresInSec, result.user)
                _authUiState.value = AuthUiState(
                    checkingSession = false,
                    authenticated = true,
                    loading = false,
                    user = result.user,
                    errorMessage = null,
                )
                logClientInfo("auth.register", "success user=${result.user.id}")
            } catch (e: Exception) {
                logClientError(
                    scope = "auth.register",
                    throwable = e,
                    userHint = "注册失败",
                )
                _authUiState.update {
                    it.copy(
                        loading = false,
                        authenticated = false,
                        user = null,
                        errorMessage = userFriendlyAuthError(e, action = "register"),
                    )
                }
            }
        }
    }

    fun logout() {
        val token = bearerToken
        val serverUrl = _uiState.value.settings.serverUrl
        sessionGeneration++
        sessionJob.cancel()
        bearerToken = ""
        _authUiState.value = AuthUiState(checkingSession = false)
        resetFlowAfterLogout()
        sessionJob = SupervisorJob(viewModelScope.coroutineContext[Job])
        viewModelScope.launch {
            sessionRepository.clearSession()
            logClientInfo("auth.logout", "local_session_cleared")
            if (token.isNotBlank()) {
                val remoteOk = withTimeoutOrNull(3500L) {
                    try {
                        authApiClient.logout(serverUrl, token)
                        true
                    } catch (e: Exception) {
                        logClientError(
                            scope = "auth.logout.remote",
                            throwable = e,
                            userHint = "登出接口调用失败",
                        )
                        false
                    }
                } ?: false
                logClientInfo("auth.logout", "remote_revoke=$remoteOk")
            }
        }
    }

    fun switchAccount() {
        logout()
    }

    private fun resetFlowAfterLogout() {
        photoGeneration++
        retouchJob = null
        cameraAnalysis.reset()
        creationFeature.reset()
        _retouchUiState.value = RetouchUiState()
        _feedbackUiState.value = FeedbackUiState()
        _communityUiState.value = CommunityUiState()
        communityFeature.reset()
        _uiState.update {
            it.copy(
                aiEnabled = true,
                analyzingTips = false,
                lastPhotoUri = null,
                tipText = "点击 AI分析 获取构图建议",
                statusText = "请登录后开始拍摄",
                showPostCaptureChoice = false,
                overlay = it.overlay.copy(
                    grid = "none",
                    targetPointNorm = null,
                    bboxNorm = null,
                    subjectCenterNorm = null,
                ),
                moveHintText = "",
            )
        }
    }

    private fun mergeSessionProfile(remoteUser: AuthUser, session: com.liveaicapture.mvp.data.StoredSession): AuthUser {
        return remoteUser
    }

    private fun persistProfile(user: AuthUser) {
        _authUiState.update { it.copy(user = user, errorMessage = null) }
        viewModelScope.launch(sessionJob) {
            sessionRepository.updateProfile(user)
        }
    }

    fun setAiEnabled(enabled:Boolean)=cameraAnalysis.setAiEnabled(enabled)
    fun onCameraSessionEntered()=cameraAnalysis.onCameraSessionEntered()
    fun onCameraSessionExited()=cameraAnalysis.onCameraSessionExited()
    fun onFrame(imageProxy:ImageProxy,lensFacing:String="back")=cameraAnalysis.onFrame(imageProxy,lensFacing)
    fun attachShootingReference(reference:com.liveaicapture.mvp.data.ShootingReference) {
        _uiState.update{it.copy(shootingReference=reference)}
        cameraAnalysis.setShootingGoal(reference.goal)
    }
    fun clearShootingReference() {
        _uiState.update{it.copy(shootingReference=null)}
        cameraAnalysis.setShootingGoal("")
    }
    fun compareShootingReference()=cameraAnalysis.compareReference()
    fun setShootingGoal(goal:String)=cameraAnalysis.setShootingGoal(goal)
    fun setAutoGuidance(enabled:Boolean)=cameraAnalysis.setAutoGuidance(enabled)
    fun requestAiAnalyze()=cameraAnalysis.requestAiAnalyze()
    fun requestRefinedGuidance()=cameraAnalysis.requestAiAnalyze(true)
    fun onExposureChanged(index:Int)=cameraAnalysis.onExposureChanged(index)

    fun onPhotoCaptured(savedUri: String?) {
        retouchJob?.cancel()
        photoGeneration++
        logClientInfo("photo.capture", "savedUri=${savedUri ?: "null"}")
        _uiState.update {
            it.copy(
                photoCount = it.photoCount + 1,
                lastPhotoUri = savedUri,
                showPostCaptureChoice = false,
                statusText = "照片已保存",
            )
        }
        val aspectRatio = savedUri?.let { photoMedia.readPhotoAspectRatio(it) } ?: (3f / 4f)
        _retouchUiState.value = RetouchUiState(
            originalPhotoUri = savedUri,
            originalPhotoAspectRatio = aspectRatio,
            previewAspectRatio = aspectRatio,
            sceneHint = _uiState.value.detectedScene,
        )
        _feedbackUiState.value = FeedbackUiState()
    }

    fun onGalleryPhotoSelected(uri: String?) {
        if (uri.isNullOrBlank()) return
        retouchJob?.cancel()
        photoGeneration++
        logClientInfo("photo.gallery", "selectedUri=$uri")
        _uiState.update {
            it.copy(
                lastPhotoUri = uri,
                showPostCaptureChoice = false,
                statusText = "已连接系统图库",
            )
        }
        val aspectRatio = photoMedia.readPhotoAspectRatio(uri)
        _retouchUiState.value = RetouchUiState(
            originalPhotoUri = uri,
            originalPhotoAspectRatio = aspectRatio,
            previewAspectRatio = aspectRatio,
            sceneHint = _uiState.value.detectedScene,
        )
        _feedbackUiState.value = FeedbackUiState()
    }

    fun dismissPostCaptureChoice() {
        _uiState.update { it.copy(showPostCaptureChoice = false) }
    }

    fun updateRetouchPreset(preset: RetouchPreset) {
        _retouchUiState.update { it.copy(preset = preset, requestId = "", errorMessage = null) }
    }

    fun updateRetouchMode(mode: RetouchMode) {
        _retouchUiState.update { it.copy(mode = mode, requestId = "", errorMessage = null) }
    }

    fun updateRetouchCustomPrompt(prompt: String) {
        _retouchUiState.update { it.copy(customPrompt = prompt.take(240), requestId = "", errorMessage = null) }
    }

    fun updateRetouchStrength(strength: Float) {
        _retouchUiState.update { it.copy(strength = strength.coerceIn(0f, 1f), requestId = "", errorMessage = null) }
    }

    fun applyRetouch() {
        val current = _retouchUiState.value
        val sourceUri = current.originalPhotoUri
        if (sourceUri.isNullOrBlank() && current.currentInputBase64.isNullOrBlank()) {
            _retouchUiState.update { it.copy(errorMessage = "未找到原图，请重新拍摄") }
            return
        }
        if (!_authUiState.value.authenticated || bearerToken.isBlank()) {
            _retouchUiState.update { it.copy(errorMessage = "请先登录后再使用 AI 修图") }
            return
        }
        if (current.mode == RetouchMode.CUSTOM && current.customPrompt.trim().isBlank()) {
            _retouchUiState.update { it.copy(errorMessage = "请输入自定义修图提示词") }
            return
        }
        if (current.applying) {
            return
        }

        val requestPhoto = photoGeneration
        retouchJob?.cancel()
        retouchJob = viewModelScope.launch(sessionJob) {
            val requestToken = bearerToken
            logClientInfo("retouch.apply", "start mode=${current.mode.raw} preset=${current.preset.raw}")
            _retouchUiState.update { it.copy(applying = true, requestId = "", errorMessage = null) }
            try {
                val imageBase64 = current.currentInputBase64?.takeIf { it.isNotBlank() }
                    ?: sourceUri?.let { photoMedia.encodePhotoUriToBase64(it) }
                    ?: throw IllegalStateException("missing retouch source")
                val customPrompt = if (current.mode == RetouchMode.CUSTOM) current.customPrompt.trim() else null
                val result = retouchApiClient.retouch(
                    serverUrl = _uiState.value.settings.serverUrl,
                    bearerToken = requestToken,
                    imageBase64 = imageBase64,
                    preset = current.preset.raw,
                    strength = current.strength,
                    sceneHint = current.sceneHint.raw,
                    customPrompt = customPrompt,
                )
                if (requestPhoto != photoGeneration) return@launch
                if (result.imageBase64.isBlank()) {
                    throw IllegalStateException("empty retouched image")
                }
                _retouchUiState.update {
                    it.copy(
                        applying = false,
                        currentInputBase64 = result.imageBase64,
                        previewBase64 = result.imageBase64,
                        previewAspectRatio = photoMedia.readBase64AspectRatio(result.imageBase64) { _retouchUiState.value.previewAspectRatio },
                        provider = result.provider,
                        model = result.model,
                        requestId = result.requestId,
                        errorMessage = null,
                    )
                }
                logClientInfo("retouch.apply", "success model=${result.model} req=${result.requestId}")
            } catch (e: Exception) {
                if (e is CancellationException) throw e
                if (requestPhoto != photoGeneration) return@launch
                logClientError(
                    scope = "retouch.apply",
                    throwable = e,
                    userHint = "AI 修图失败",
                )
                _retouchUiState.update {
                    it.copy(
                        applying = false,
                        requestId = extractRequestId(e),
                        errorMessage = userFriendlyRetouchError(e),
                    )
                }
            }
        }
    }

    fun continueWithOriginalPhoto() {
        val sourceUri = _retouchUiState.value.originalPhotoUri ?: return
        _uiState.update { it.copy(showPostCaptureChoice = false) }
        _feedbackUiState.value = FeedbackUiState(
            visible = true,
            photoUri = sourceUri,
            photoBase64 = null,
            photoAspectRatio = _retouchUiState.value.originalPhotoAspectRatio,
            isRetouched = false,
            scene = _uiState.value.detectedScene,
            tipText = _uiState.value.tipText,
            publishSceneType = _uiState.value.detectedScene.raw,
        )
    }

    fun restartRetouchFromOriginal() {
        val current = _retouchUiState.value
        _retouchUiState.value = current.copy(
            currentInputBase64 = null,
            mode = RetouchMode.TEMPLATE,
            preset = RetouchPreset.BG_CLEANUP,
            customPrompt = "",
            strength = 0.35f,
            applying = false,
            previewBase64 = null,
            previewAspectRatio = current.originalPhotoAspectRatio,
            provider = "",
            model = "",
            requestId = "",
            errorMessage = null,
        )
    }

    fun continueRetouchFromCurrentResult() {
        val current = _retouchUiState.value
        val preview = current.previewBase64?.takeIf { it.isNotBlank() } ?: return
        _retouchUiState.value = current.copy(
            currentInputBase64 = preview,
            applying = false,
            requestId = "",
            errorMessage = null,
        )
    }

    fun continueRetouchWithCurrentSettings() {
        continueRetouchFromCurrentResult()
        applyRetouch()
    }

fun continueWithRetouchedPhoto() {
        val retouched = _retouchUiState.value.previewBase64
        _uiState.update { it.copy(showPostCaptureChoice = false) }
        if (retouched.isNullOrBlank()) {
            continueWithOriginalPhoto()
            return
        }
        _feedbackUiState.value = FeedbackUiState(
            visible = true,
            photoUri = _retouchUiState.value.originalPhotoUri,
            photoBase64 = retouched,
            photoAspectRatio = _retouchUiState.value.previewAspectRatio,
            isRetouched = true,
            scene = _uiState.value.detectedScene,
            tipText = _uiState.value.tipText,
            publishSceneType = _uiState.value.detectedScene.raw,
        )
    }

    fun updateFeedbackRating(value: Int) {
        _feedbackUiState.update {
            it.copy(rating = value.coerceIn(1, 5), errorMessage = null)
        }
    }

    fun updateFeedbackReviewText(value: String) {
        _feedbackUiState.update {
            it.copy(reviewText = value.take(280), errorMessage = null)
        }
    }

    fun updateFeedbackPublishEnabled(enabled: Boolean) {
        _feedbackUiState.update {
            it.copy(publishToCommunity = enabled, errorMessage = null)
        }
    }

    fun updateFeedbackPublishPlaceTag(value: String) {
        _feedbackUiState.update {
            it.copy(publishPlaceTag = value.take(48), errorMessage = null)
        }
    }

    fun updateFeedbackPublishSceneType(value: String) {
        val normalized = value.trim().lowercase()
        _feedbackUiState.update {
            it.copy(publishSceneType = normalized, errorMessage = null)
        }
    }

    fun submitFeedback() {
        val current = _feedbackUiState.value
        if (!current.visible || current.submitting) return
        if (!_authUiState.value.authenticated || bearerToken.isBlank()) {
            _feedbackUiState.update { it.copy(errorMessage = "请先登录") }
            return
        }
        if (current.publishToCommunity && current.photoUri.isNullOrBlank() && current.photoBase64.isNullOrBlank()) {
            _feedbackUiState.update { it.copy(errorMessage = "未找到可发布图片，请重新拍摄") }
            return
        }

        viewModelScope.launch(sessionJob) {
            val requestToken = bearerToken
            logClientInfo("feedback.submit", "start rating=${current.rating} retouch=${current.isRetouched}")
            _feedbackUiState.update { it.copy(submitting = true, errorMessage = null) }
            try {
                val feedbackId = feedbackApiClient.submit(
                    serverUrl = _uiState.value.settings.serverUrl,
                    bearerToken = requestToken,
                    rating = current.rating,
                    scene = current.scene.raw,
                    tipText = current.tipText,
                    photoUri = current.photoUri,
                    isRetouch = current.isRetouched,
                    reviewText = current.reviewText.trim(),
                    sessionMeta = buildJsonObject {
                        val retouchState = _retouchUiState.value
                        val presetValue = if (retouchState.mode == RetouchMode.CUSTOM) "custom" else retouchState.preset.raw
                        put("frame_count", JsonPrimitive(_uiState.value.sessionFrameCount))
                        put("tip_count", JsonPrimitive(_uiState.value.sessionTipCount))
                        put("photo_count", JsonPrimitive(_uiState.value.photoCount))
                        put("capture_mode", JsonPrimitive(_uiState.value.settings.captureMode.raw))
                        put("guide_provider", JsonPrimitive(_uiState.value.settings.guideProvider.raw))
                        put("retouch_preset", JsonPrimitive(presetValue))
                        put("retouch_mode", JsonPrimitive(retouchState.mode.raw))
                    },
                )

                if (feedbackId <= 0) throw IllegalStateException("反馈提交失败")
                var publishedPostId: Int? = null
                if (current.publishToCommunity) {
                    val imageBase64 = current.photoBase64?.takeIf { it.isNotBlank() }
                        ?: current.photoUri?.let { photoMedia.encodePhotoUriToBase64(it) }
                        ?: throw IllegalStateException("未找到可发布图片")
                    val post = communityApiClient.publishPost(
                        serverUrl = _uiState.value.settings.serverUrl,
                        bearerToken = requestToken,
                        feedbackId = feedbackId,
                        imageBase64 = imageBase64,
                        placeTag = current.publishPlaceTag.trim(),
                        sceneType = current.publishSceneType.takeIf { it.isNotBlank() },
                    )
                    publishedPostId = post.id.takeIf { it > 0 }
                    refreshCommunityFeed()
                }
                _feedbackUiState.update {
                    it.copy(
                        submitting = false,
                        submitted = true,
                        publishedPostId = publishedPostId,
                        errorMessage = null,
                    )
                }
                logClientInfo("feedback.submit", "success feedbackId=$feedbackId postId=${publishedPostId ?: -1}")
            } catch (e: Exception) {
                logClientError(
                    scope = "feedback.submit",
                    throwable = e,
                    userHint = "反馈提交失败",
                )
                _feedbackUiState.update {
                    it.copy(
                        submitting = false,
                        submitted = false,
                        errorMessage = "反馈提交失败，请稍后重试",
                    )
                }
            }
        }
    }

    fun finishFeedbackFlow() {
        _feedbackUiState.value = FeedbackUiState()
        _retouchUiState.value = RetouchUiState()
        _uiState.update { it.copy(statusText = "反馈已提交，感谢支持", showPostCaptureChoice = false) }
    }

    fun dismissFeedbackScreen() {
        _feedbackUiState.update {
            it.copy(
                visible = false,
                submitting = false,
                submitted = false,
                errorMessage = null,
            )
        }
    }

    private val postViews = com.liveaicapture.mvp.network.PostViewRepository()

    fun recordPostViewed(postId: Int) {
        if (bearerToken.isBlank()) return
        val token = bearerToken
        val server = _uiState.value.settings.serverUrl
        viewModelScope.launch(sessionJob) {
            try { postViews.record(server, token, postId) }
            catch (ce: CancellationException) { throw ce }
            catch (_: Exception) { /* An offline view must not block reading a post. */ }
        }
    }

    fun useLatestPhotoForCreation() {
        val latest = _uiState.value.lastPhotoUri ?: _feedbackUiState.value.photoUri
        if (!latest.isNullOrBlank() && latest != _communityUiState.value.personImageUri)
            updateCommunityPersonImageUri(latest)
    }

    fun saveAgentResult(jobId: Int, onSaved: (String?) -> Unit) {
        val token = bearerToken
        val generation = sessionGeneration
        viewModelScope.launch(sessionJob) {
            val uri = try {
                val result = communityApiClient.getCreativeJob(_uiState.value.settings.serverUrl, token, jobId)
                currentCoroutineContext().ensureActive()
                if (generation != sessionGeneration || token != bearerToken || result.status != "success") null
                else result.composedImageBase64?.let { data ->
                    kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
                        photoMedia.saveBase64ToGallery(data, "Cammate_Agent")
                    }
                }
            } catch (ce: CancellationException) { throw ce }
            catch (_: Exception) { null }
            onSaved(uri)
        }
    }

    fun clearCommunityError() = communityFeature.clearCommunityError()
    fun updateDirectPublishImageUri(uri: String?) = communityFeature.updateDirectPublishImageUri(uri)
    fun prepareDirectPublish(imageUri: String?) = communityFeature.prepareDirectPublish(imageUri)
    fun useLatestPhotoForDirectPublish() = communityFeature.useLatestPhotoForDirectPublish()
    fun updateDirectPublishPlaceTag(value: String) = communityFeature.updateDirectPublishPlaceTag(value)
    fun updateDirectPublishSceneType(value: String) = communityFeature.updateDirectPublishSceneType(value)
    fun updateDirectPublishCaption(value: String) = communityFeature.updateDirectPublishCaption(value)
    fun updateDirectPublishReviewText(value: String) = communityFeature.updateDirectPublishReviewText(value)
    fun consumePublishSuccess() = communityFeature.consumePublishSuccess()
    fun updateDirectPublishRating(value: Int?) = communityFeature.updateDirectPublishRating(value)
    fun startRelayFromPost(parentPostId: Int) = communityFeature.startRelayFromPost(parentPostId)
    fun resetDirectPublishToNormal() = communityFeature.resetDirectPublishToNormal()
    fun usePostAsTemplate(templatePostId: Int) = communityFeature.usePostAsTemplate(templatePostId)
    fun publishDirectPost() = communityFeature.publishDirectPost()
    fun refreshCommunityFeed(reset: Boolean = true) = communityFeature.refreshCommunityFeed(reset)
    fun updateRecommendationPlaceTag(value: String) = communityFeature.updateRecommendationPlaceTag(value)
    fun updateRecommendationSceneType(value: String) = communityFeature.updateRecommendationSceneType(value)
    fun refreshRecommendations() = communityFeature.refreshRecommendations()
    fun togglePostLike(post: CommunityPostItem) = communityFeature.togglePostLike(post)
    fun updateCommentDraft(postId: Int, value: String) = communityFeature.updateCommentDraft(postId, value)
    fun loadComments(postId: Int) = communityFeature.loadComments(postId)
    fun submitComment(postId: Int) = communityFeature.submitComment(postId)
    fun deleteComment(postId: Int, commentId: Int) = communityFeature.deleteComment(postId, commentId)
    fun deletePost(postId: Int) = communityFeature.deletePost(postId)
    fun requestRemakeGuide(templatePostId: Int) = communityFeature.requestRemakeGuide(templatePostId)
    fun applyRemakeGuideToCamera() = communityFeature.applyRemakeGuideToCamera()
    fun enterCreationDraft(mode:String) = creationFeature.enterDraft(mode)
    fun selectPoseReferencePost(postId:Int?) = communityFeature.selectCommunityReferencePost(postId)
    fun selectCommunityReferencePost(postId: Int?) {
        communityFeature.selectCommunityReferencePost(postId)
        _communityUiState.update{it.copy(composeErrorCode="",cocreateErrorCode="")}
        creationFeature.rememberDraft()
    }
    fun analyzeLatestPhotoForRemake() = communityFeature.analyzeLatestPhotoForRemake()
    fun updateCommunityPersonImageUri(uri: String?) = creationFeature.updateCommunityPersonImageUri(uri)
    fun forgetDeletedCreations(ids:Set<Int>)=creationFeature.forgetDeleted(ids)
    fun updateCommunityReferenceImageUri(uri: String) = creationFeature.updateCommunityReferenceImageUri(uri)
    fun updateComposeCreativePrompt(value: String) = creationFeature.updateComposeCreativePrompt(value)
    fun updateCommunityComposeStrength(value: Float) = creationFeature.updateCommunityComposeStrength(value)
    fun clearComposedPreview() = creationFeature.clearComposedPreview()
    fun resumeCreativeJobs() = creationFeature.resumeCreativeJobs()
    fun composeCommunityImage() = creationFeature.composeCommunityImage()
    fun retryComposeJob() = creationFeature.retryComposeJob()
    fun cancelComposeJob() = creationFeature.cancelComposeJob()
    fun saveComposedPreviewToGallery(onSaved: (String?) -> Unit = {}) = creationFeature.saveComposedPreviewToGallery(onSaved)
    fun updateCocreatePersonAUri(uri: String?) = creationFeature.updateCocreatePersonAUri(uri)
    fun updateCocreatePersonBUri(uri: String?) = creationFeature.updateCocreatePersonBUri(uri)
    fun clearCocreatePreview() = creationFeature.clearCocreatePreview()
    fun composeCocreateImage() = creationFeature.composeCocreateImage()
    fun retryCocreateJob() = creationFeature.retryCocreateJob()
    fun cancelCocreateJob() = creationFeature.cancelCocreateJob()
    fun saveCocreatePreviewToGallery(onSaved: (String?) -> Unit = {}) = creationFeature.saveCocreatePreviewToGallery(onSaved)
    private fun statusByProvider(provider: GuideProvider, aiEnabled: Boolean): String {
        if (!aiEnabled) return "识别已关闭"
        return "云端分析可用"
    }

    private fun logClientError(scope: String, throwable: Throwable?, userHint: String) {
        if (throwable is CancellationException) throw throwable
        val rawMessage = throwable?.let { "${it.javaClass.simpleName}: ${it.message}" } ?: "no throwable"
        if (throwable != null) {
            appLogger.e(TAG, "[$scope] $userHint | $rawMessage", throwable)
        } else {
            appLogger.e(TAG, "[$scope] $userHint | $rawMessage")
        }
        if (_uiState.value.settings.debugEnabled) {
            _uiState.update { state ->
                val merged = listOf(state.debugRaw, "ERR[$scope] $rawMessage")
                    .filter { it.isNotBlank() }
                    .takeLast(12)
                    .joinToString("\n")
                state.copy(debugRaw = merged.takeLast(4000))
            }
        }
    }

    private fun logClientInfo(scope: String, message: String) {
        appLogger.i(TAG, "[$scope] $message")
    }

    private fun syncCommunityAuthHeader() {
        _communityUiState.update {
            it.copy(
                authHeader = if (bearerToken.isNotBlank()) "Bearer $bearerToken" else "",
            )
        }
    }

    fun updateServerUrl(value: String) {
        viewModelScope.launch { settingsRepository.updateServerUrl(value) }
    }

    fun updateIntervalMs(value: Long) {
        viewModelScope.launch { settingsRepository.updateIntervalMs(value) }
    }

    fun updateVoiceEnabled(value: Boolean) {
        viewModelScope.launch { settingsRepository.updateVoiceEnabled(value) }
    }

    fun updateDebugEnabled(value: Boolean) {
        viewModelScope.launch { settingsRepository.updateDebugEnabled(value) }
    }

    fun updateGuideProvider(provider: GuideProvider) {
        viewModelScope.launch { settingsRepository.updateGuideProvider(provider) }
    }

    fun updateCaptureMode(mode:CaptureMode)=cameraAnalysis.updateCaptureMode(mode)

    fun saveSettings(
        serverUrl: String,
        intervalMs: Long,
        voiceEnabled: Boolean,
        debugEnabled: Boolean,
        guideProvider: GuideProvider,
        captureMode: CaptureMode,
        onSaved: (() -> Unit)? = null,
    ) {
        viewModelScope.launch {
            settingsRepository.updateAll(
                AppSettings(
                    serverUrl = serverUrl,
                    intervalMs = intervalMs,
                    voiceEnabled = voiceEnabled,
                    debugEnabled = debugEnabled,
                    guideProvider = guideProvider,
                    captureMode = captureMode,
                ),
            )
            logClientInfo("settings.save", "updated and persisted")
            onSaved?.invoke()
        }
    }

    fun resetSettings() {
        viewModelScope.launch { settingsRepository.resetDefaults() }
    }

    override fun onCleared() {
        cameraAnalysis.close()
        creationFeature.reset()
        super.onCleared()
    }

}
