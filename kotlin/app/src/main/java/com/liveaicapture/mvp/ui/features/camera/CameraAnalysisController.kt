package com.liveaicapture.mvp.ui.features.camera

import android.app.Application
import android.util.Base64
import androidx.camera.core.ImageProxy
import com.liveaicapture.mvp.camera.FrameEncoder
import com.liveaicapture.mvp.camera.GuidanceMemory
import com.liveaicapture.mvp.data.AnalyzeEvent
import com.liveaicapture.mvp.data.AuthUiState
import com.liveaicapture.mvp.data.CameraUiState
import com.liveaicapture.mvp.data.CaptureMode
import com.liveaicapture.mvp.data.GuideProvider
import com.liveaicapture.mvp.data.SettingsRepository
import com.liveaicapture.mvp.network.SceneApiClient
import com.liveaicapture.mvp.tts.TtsSpeaker
import com.liveaicapture.mvp.ui.preview.computeRotatedAspectRatio
import com.liveaicapture.mvp.ui.preview.blendOffset
import com.liveaicapture.mvp.ui.preview.buildMoveHintText
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update

/** Camera frame/request coordination. Does not own UI navigation, photos or creative jobs. */
class CameraAnalysisController(
    private val application: Application,
    private val viewModelScope: CoroutineScope,
    private val _uiState: MutableStateFlow<CameraUiState>,
    private val _authUiState: StateFlow<AuthUiState>,
    private val settingsRepository: SettingsRepository,
    private val tokenProvider: () -> String,
    private val jobProvider: () -> Job,
    private val generationProvider: () -> Long,
    private val onError: (String,Throwable?,String) -> Unit,
    private val onInfo: (String,String) -> Unit,
) {
    companion object {
        private const val UI_STABILITY_PUBLISH_INTERVAL_MS = 320L
        private const val STABLE_SCENE_DETECT_INTERVAL_MS = 900L
        private const val UNSTABLE_SCENE_DETECT_INTERVAL_MS = 1_400L
        private const val MIN_UNSTABLE_SCENE_DETECT_INTERVAL_MS = 650L
        private const val SCENE_SWITCH_BOOST_INTERVAL_MS = 500L
    }
    private val bearerToken get()=tokenProvider()
    private val sessionJob get()=jobProvider()
    private val sessionGeneration get()=generationProvider()
    private val sceneApiClient=SceneApiClient()
    private val cloudGuidance by lazy {
        CameraGuidanceRequest(_uiState,liveGuidance,{cameraActive},{latestLensFacing},{bearerToken},
            {currentExposureCompensation},{sessionGeneration},{applyEvent(it)},onError)
    }
    private val sceneTracker=CameraSceneTracker(_uiState)
    private val guidanceProgress=com.liveaicapture.mvp.camera.GuidanceProgress()
    private var ttsSpeaker: TtsSpeaker?=null
    private fun logClientError(scope:String,throwable:Throwable?,userHint:String)=onError(scope,throwable,userHint)
    private fun logClientInfo(scope:String,message:String)=onInfo(scope,message)
    fun compareReference() {
        val reference=_uiState.value.shootingReference?:return
        if(_uiState.value.analyzingTips||!cameraActive)return
        val frame=synchronized(frameLock){latestFrameJpeg?.copyOf()}
        if(frame==null){_uiState.update{it.copy(statusText="还没有取景画面，请稍后再试")};return}
        val capturedAt=latestFrameCapturedAtMs
        if(System.currentTimeMillis()-capturedAt>2500){_uiState.update{it.copy(statusText="取景正在刷新，请再点一次")};return}
        val stamp=liveGuidance.stamp();val epoch=sessionGeneration
        val host=_uiState.value.settings.serverUrl;val auth=bearerToken
        _uiState.update{it.copy(analyzingTips=true,statusText="正在对比参考")}
        currentAnalyzeJob=viewModelScope.launch(sessionJob) {
            CameraReferenceRequest(_uiState,liveGuidance,{cameraActive},{sessionGeneration})
                .run(reference,frame,stamp,epoch,host,auth)
        }
    }

    fun close() { currentAnalyzeJob?.cancel();ttsSpeaker?.shutdown();ttsSpeaker=null }
    fun reset() {
        close();liveGuidance.reset();sceneTracker.reset()
        synchronized(frameLock) { latestFrameJpeg=null; latestFrameStable=false }
        synchronized(requestGate) { analyzeInFlight=false;sceneDetectInFlight=false }
        guidanceMemory.clear();currentExposureCompensation=0
        _uiState.update{it.copy(shootingReference=null)}
    }
    fun updateCaptureMode(mode: CaptureMode) {
        sceneTracker.reset();lastSceneClassifyAt=0
        viewModelScope.launch { settingsRepository.updateCaptureMode(mode) }
    }
    fun onExposureChanged(actualIndex: Int) { currentExposureCompensation=actualIndex }
    private val liveGuidance = com.liveaicapture.mvp.camera.LiveGuidancePolicy()
    @Volatile private var cameraActive = false
    @Volatile private var lastAcceptedSceneAtMs = 0L
    private val requestGate = Any()
    private var analyzeInFlight = false
    private var sceneDetectInFlight = false
    private var currentAnalyzeJob: Job? = null
    private var currentExposureCompensation = 0
    private var latestLensFacing = "back"

    private val frameLock = Any()
    private var latestFrameJpeg: ByteArray? = null
    private var latestFrameRotation = 0
    private var latestFrameCapturedAtMs = 0L
    private var latestFrameStable = false
    private var latestFrameStabilityScore = 0f
    private var latestFrameContextStamp = 0L
    private var lastFrameContextKey = ""
    private var lastSceneClassifyAt = 0L
    private val frameStability = com.liveaicapture.mvp.camera.FrameStability()
    private var lastUiStabilityUpdateAtMs = 0L
    private var lastPublishedAspectRatio = 4f / 3f
    private var lastPublishedStable = false
    private var lastPublishedStabilityScore = 0f
    private val guidanceMemory = GuidanceMemory()
    private var nextAnalyzeAllowedAtMs = 0L
    fun setAiEnabled(enabled: Boolean) {
        if (!enabled) { currentAnalyzeJob?.cancel();liveGuidance.reset() }
        _uiState.update {
            it.copy(
                aiEnabled = enabled,
                statusText = statusByProvider(it.settings.guideProvider, enabled),
            )
        }
    }

    fun onCameraSessionEntered() {
        cameraActive = true
        synchronized(frameLock) { latestFrameJpeg = null; latestFrameCapturedAtMs = 0; latestFrameStable=false }
        _uiState.update { it.copy(guidanceState="idle",guidanceObservation="",guidanceProgress="",guidanceStale=false,guidanceRepeated=false, sceneConfidence=0f,
            tipText="取好景，点更新获取一句建议",overlay=it.overlay.copy(targetPointNorm=null,bboxNorm=null,subjectCenterNorm=null)) }
        guidanceMemory.clear()
        lastFrameContextKey = ""
        guidanceProgress.reset()
        frameStability.reset()
        liveGuidance.reset()
        lastAcceptedSceneAtMs = 0L
        lastSceneClassifyAt = 0L
        sceneTracker.reset()
        _uiState.update { it.copy(showPostCaptureChoice = false, sessionTipCount = 0) }
    }

    fun onCameraSessionExited() {
        cameraActive = false
        liveGuidance.reset()
        currentAnalyzeJob?.cancel()
        ttsSpeaker?.shutdown();ttsSpeaker=null
        _uiState.update { it.copy(autoGuidanceEnabled = false, analyzingTips = false) }
    }

    fun onFrame(imageProxy: ImageProxy, lensFacing: String = "back") {
        val frameGeneration = sessionGeneration
        val snapshot = _uiState.value
        val rotationDegrees = imageProxy.imageInfo.rotationDegrees
        val now = System.currentTimeMillis()
        latestLensFacing = if (lensFacing == "front") "front" else "back"

        val frameAspectRatio = computeRotatedAspectRatio(
            width = imageProxy.cropRect.width(),
            height = imageProxy.cropRect.height(),
            rotationDegrees = rotationDegrees,
        )

        val frameKey = "$lensFacing:$rotationDegrees:${snapshot.settings.captureMode.raw}"
        if (frameKey != lastFrameContextKey) {
            frameStability.reset()
            lastFrameContextKey = frameKey
        }
        val signal = frameStability.observe(imageProxy, now)
        val stabilityScore = signal.stabilityScore
        val isStable = signal.stable
        val beforeStamp = liveGuidance.stamp()
        liveGuidance.observe(now, isStable, "$frameKey:${signal.viewRevision}")
        if (beforeStamp != liveGuidance.stamp()) clearGuidanceContext()
        if (now - lastAcceptedSceneAtMs > 3500 && snapshot.overlay.bboxNorm != null) {
            _uiState.update { it.copy(overlay = it.overlay.copy(bboxNorm = null, subjectCenterNorm = null), moveHintText = "") }
        }
        val shouldPublishStability = (
            now - lastUiStabilityUpdateAtMs >= UI_STABILITY_PUBLISH_INTERVAL_MS ||
                abs(frameAspectRatio - lastPublishedAspectRatio) >= 0.01f ||
                (lensFacing == "front") != snapshot.overlay.sourceMirrored ||
                isStable != lastPublishedStable ||
                abs(stabilityScore - lastPublishedStabilityScore) >= 0.08f
            )
        if (shouldPublishStability) {
            _uiState.update {
                it.copy(
                    overlay = it.overlay.copy(
                        sourceAspectRatio = frameAspectRatio,
                        sourceMirrored = lensFacing == "front",
                    ),
                    frameStable = isStable,
                    stabilityScore = stabilityScore,
                )
            }
            lastUiStabilityUpdateAtMs = now
            lastPublishedAspectRatio = frameAspectRatio
            lastPublishedStable = isStable
            lastPublishedStabilityScore = stabilityScore
        }

        if (!cameraActive || !snapshot.aiEnabled) {
            return
        }

        val unstableDetectInterval = snapshot.settings.intervalMs
            .coerceIn(MIN_UNSTABLE_SCENE_DETECT_INTERVAL_MS, UNSTABLE_SCENE_DETECT_INTERVAL_MS)
        val baseClassifyInterval = if (isStable) {
            STABLE_SCENE_DETECT_INTERVAL_MS
        } else {
            unstableDetectInterval
        }
        val classifyInterval = if (now < sceneTracker.sceneFastDetectUntilMs) {
            min(baseClassifyInterval, SCENE_SWITCH_BOOST_INTERVAL_MS)
        } else {
            baseClassifyInterval
        }
        val shouldClassify = now - lastSceneClassifyAt >= classifyInterval
        val canClassifyNow = shouldClassify &&
            _authUiState.value.authenticated &&
            bearerToken.isNotBlank() &&
            !isSceneDetectBusy()
        // Keep a fresh picture even while handheld motion makes the stability hint fluctuate.
        val shouldRefreshAnalyzeFrame = now - latestFrameCapturedAtMs >= 700L
        val shouldEncodeFrame = canClassifyNow || shouldRefreshAnalyzeFrame || latestFrameJpeg == null
        if (!shouldEncodeFrame) {
            return
        }

        val jpegBytes = try {
            FrameEncoder.imageProxyToJpegBytes(imageProxy)
        } catch (e: Exception) {
            logClientError(
                scope = "camera.frame.encode",
                throwable = e,
                userHint = "帧编码失败",
            )
            _uiState.update { it.copy(statusText = "帧编码失败") }
            return
        }

        if (shouldEncodeFrame) {
            synchronized(frameLock) {
                latestFrameJpeg = jpegBytes
                latestFrameRotation = rotationDegrees
                latestFrameCapturedAtMs = now
                latestFrameStable = isStable
                latestFrameStabilityScore = stabilityScore
                latestFrameContextStamp = liveGuidance.stamp()
            }
        }

        val guidanceSnapshot = _uiState.value
        val continuousEnabled = guidanceSnapshot.autoGuidanceEnabled &&
            guidanceSnapshot.settings.guideProvider != GuideProvider.LOCAL &&
            _authUiState.value.authenticated && now >= nextAnalyzeAllowedAtMs
        if (liveGuidance.shouldGuide(now, continuousEnabled, guidanceSnapshot.analyzingTips,
                guidanceSnapshot.guidanceState, guidanceSnapshot.guidanceNeedsRecheck)) {
            viewModelScope.launch(sessionJob) { requestAiAnalyze() }
        }
        if (!canClassifyNow) return
        if (!tryAcquireSceneDetect()) return
        lastSceneClassifyAt = now

        val serverUrl = snapshot.settings.serverUrl
        val mode = snapshot.settings.captureMode
        val sceneHint = _uiState.value.detectedScene.raw
        val requestBytes = runCatching { FrameEncoder.imageProxyToJpegBytes(imageProxy, 512, 70) }.getOrElse { jpegBytes.copyOf() }
        val frameStamp = liveGuidance.stamp()
        val requestLens = latestLensFacing
        viewModelScope.launch(sessionJob) {
            val requestToken = bearerToken
            if (frameGeneration != sessionGeneration) return@launch
            try {
                val classified = sceneApiClient.detect(
                    serverUrl = serverUrl,
                    bearerToken = requestToken,
                    imageBase64 = Base64.encodeToString(requestBytes, Base64.NO_WRAP),
                    rotationDegrees = rotationDegrees,
                    lensFacing = requestLens,
                    captureMode = mode.raw,
                    sceneHint = sceneHint,
                )
                if (frameGeneration != sessionGeneration) return@launch
                if (!cameraActive || !liveGuidance.accepts(frameStamp, System.currentTimeMillis() - now, 2800)) return@launch
                lastAcceptedSceneAtMs = System.currentTimeMillis()
                sceneTracker.apply(classified)
                val current=_uiState.value
                val center=current.overlay.subjectCenterNorm
                val target=current.overlay.targetPointNorm
                val progress=guidanceProgress.observe(current.guidanceAction,current.frameStable,center?.x,center?.y,target?.x,target?.y)
                _uiState.update { it.copy(guidanceProgress=progress) }
                _uiState.update { it.copy(sessionFrameCount = it.sessionFrameCount + 1) }
            } catch (e: Exception) {
                logClientError(
                    scope = "camera.frame.sceneDetect",
                    throwable = e,
                    userHint = "场景识别失败",
                )
            } finally {
                if (frameGeneration == sessionGeneration) releaseSceneDetect()
            }
        }
    }

    fun setShootingGoal(goal: String) {
        val clean = goal.trim().take(160)
        if (clean != _uiState.value.shootingGoal) {
            liveGuidance.invalidateContext()
            clearGuidanceContext()
            _uiState.update { it.copy(shootingGoal = clean) }
        }
    }

    fun setAutoGuidance(enabled: Boolean) {
        _uiState.update { it.copy(autoGuidanceEnabled = enabled) }
    }

    fun requestAiAnalyze(refine:Boolean=false) {
        if (_uiState.value.settings.guideProvider == GuideProvider.LOCAL) {
            _uiState.update { it.copy(tipText="当前为基础辅助，云端图片建议未开启",statusText="可在设置中选择云端 AI") }
            return
        }
        if (!_authUiState.value.authenticated || bearerToken.isBlank()) {
            _uiState.update { it.copy(statusText = "请先登录") }
            return
        }

        val now = System.currentTimeMillis()
        if (now < nextAnalyzeAllowedAtMs) {
            val remain = ((nextAnalyzeAllowedAtMs - now) / 1000L).coerceAtLeast(1L)
            _uiState.update { it.copy(statusText = "云端冷却中，请 ${remain}s 后重试") }
            return
        }

        val frameSnapshot = synchronized(frameLock) {
            val bytes = latestFrameJpeg?.copyOf() ?: return@synchronized null
            AnalyzeFrameSnapshot(
                bytes = bytes,
                rotation = latestFrameRotation,
                capturedAtMs = latestFrameCapturedAtMs,
                stable = latestFrameStable,
                stabilityScore = latestFrameStabilityScore,
                contextStamp = latestFrameContextStamp,
            )
        }

        if (frameSnapshot == null) {
            _uiState.update { it.copy(statusText = "请先稳定取景") }
            return
        }
        if (System.currentTimeMillis() - frameSnapshot.capturedAtMs > 2500L) {
            _uiState.update { it.copy(statusText = "正在获取相机画面，请稍后更新") }
            return
        }
        if (!liveGuidance.accepts(frameSnapshot.contextStamp, 0, 18000)) return

        if (!tryAcquireAnalyzeRequest()) {
            _uiState.update { it.copy(statusText = "AI分析进行中") }
            return
        }

        _uiState.update {
            it.copy(
                analyzingTips = true,
                tipText = it.tipText.takeUnless { text -> text.isBlank() } ?: "正在观察画面…",
                tipLevel = "info",
                statusText = "AI分析中...",
            )
        }
        liveGuidance.manual(System.currentTimeMillis())
        logClientInfo("analyze.request", "started")

        val fallbackScene = _uiState.value.detectedScene
        val history = guidanceMemory.snapshot()
        currentAnalyzeJob?.cancel()
        currentAnalyzeJob = viewModelScope.launch(sessionJob) {
            val requestGeneration = sessionGeneration
            val now = System.currentTimeMillis()
            var finalStatus = statusByProvider(_uiState.value.settings.guideProvider, _uiState.value.aiEnabled)
            try {
                val activeSettings = _uiState.value.settings
                _uiState.update { it.copy(statusText = "云端思考中...") }
                finalStatus = cloudGuidance.run(
                    settings = activeSettings,
                    jpegBytes = frameSnapshot.bytes,
                    rotationDegrees = frameSnapshot.rotation,
                    stable = frameSnapshot.stable,
                    stabilityScore = frameSnapshot.stabilityScore,
                    fallbackScene = fallbackScene,
                    previousTipText = history.previous,
                    recentTipTexts = history.recent,
                    frameContextStamp = frameSnapshot.contextStamp,
                    refine = refine,
                )
            } catch (cancelled: CancellationException) {
                finalStatus = "画面变化后，请重新更新建议"
                // Keep the last advice visible, explicitly stale, until its replacement arrives.
            } catch (e: Exception) {
                logClientError(
                    scope = "analyze.request",
                    throwable = e,
                    userHint = "分析失败",
                )
                nextAnalyzeAllowedAtMs = max(nextAnalyzeAllowedAtMs, now + 2500L)
                _uiState.update {
                    it.copy(
                        tipText = "AI分析失败，请重试",
                        tipLevel = "warn",
                    )
                }
                finalStatus = "分析失败，请重试"
            } finally {
                if (requestGeneration == sessionGeneration) {
                    releaseAnalyzeRequest()
                    _uiState.update {
                        it.copy(
                            analyzingTips = false,
                            statusText = finalStatus,
                        )
                    }
                    logClientInfo("analyze.request", "finished status=$finalStatus")
                }
            }
        }
    }

    private fun applyEvent(event: AnalyzeEvent) {
        when (event) {
            is AnalyzeEvent.Guidance -> {
                guidanceProgress.reset()
                _uiState.update { it.copy(guidanceState=event.state,guidanceObservation=event.observation,
                    guidanceAction=event.actionType,guidanceProgress="",guidanceStale=false,
                    guidanceFocus=event.focus,guidanceChecks=event.checks,guidanceOptional=event.optionalInstruction,
                    guidanceSameIssue=event.state=="adjust" && event.issueKey.isNotBlank() && event.issueKey==it.guidanceIssueKey && !it.guidanceStale,
                    guidanceIssueKey=event.issueKey,
                    guidanceNeedsRecheck=event.needsVisualRecheck) }
            }
            is AnalyzeEvent.Scene, is AnalyzeEvent.Target -> Unit
            is AnalyzeEvent.Strategy -> {
                _uiState.update {
                    val blended = blendOffset(
                        previous = it.overlay.targetPointNorm,
                        incoming = event.targetPoint,
                        alpha = 1f,
                    )
                    it.copy(
                        overlay = it.overlay.copy(
                            grid = event.grid,
                            targetPointNorm = blended,
                        ),
                        moveHintText = buildMoveHintText(
                            bbox = it.overlay.bboxNorm,
                            targetPoint = blended,
                            subjectCenter = it.overlay.subjectCenterNorm,
                        ),
                    )
                }
            }

            is AnalyzeEvent.Ui -> {
                val normalizedTip = normalizeUiTipText(event.text)
                val spoken=normalizedTip+_uiState.value.guidanceOptional.takeIf{it.isNotBlank()}?.let{" 可选：$it"}.orEmpty()
                val changed = if (event.level == "info") guidanceMemory.remember(spoken) else true
                _uiState.update {
                    it.copy(
                        tipText = normalizedTip,
                        tipLevel = event.level,
                        sessionTipCount = it.sessionTipCount + 1,
                        guidanceStale = false,
                        guidanceRepeated = !changed,
                    )
                }
                if (event.level != "info") {
                    val lowered = normalizedTip.lowercase()
                    if (lowered.contains("限流") || lowered.contains("冷却")) {
                        nextAnalyzeAllowedAtMs = max(nextAnalyzeAllowedAtMs, System.currentTimeMillis() + 10_000L)
                    }
                }
                if (changed && !_uiState.value.guidanceSameIssue && _uiState.value.settings.voiceEnabled) {
                    getOrCreateTtsSpeaker().speak(spoken, enabled = true)
                }
            }

            is AnalyzeEvent.Error -> {
                _uiState.update { it.copy(tipText = event.text, tipLevel = "warn", statusText = event.text) }
                if (event.text.contains("限流") || event.text.contains("冷却")) {
                    nextAnalyzeAllowedAtMs = max(nextAnalyzeAllowedAtMs, System.currentTimeMillis() + 10_000L)
                }
            }

            is AnalyzeEvent.Param -> {
                _uiState.update {
                    it.copy(exposureSuggestion = event.exposureCompensation)
                }
            }

            AnalyzeEvent.Done -> Unit
        }
    }

    private fun tryAcquireAnalyzeRequest(): Boolean {
        synchronized(requestGate) {
            if (analyzeInFlight) return false
            analyzeInFlight = true
            return true
        }
    }

    private fun clearGuidanceContext() {
        guidanceMemory.clear()
        guidanceProgress.reset()
        _uiState.update {
            it.copy(guidanceStale = it.guidanceStale || it.guidanceState != "idle",
                guidanceState = "idle", guidanceObservation = "", guidanceAction = "none",
                guidanceFocus = "overall", guidanceChecks = emptyMap(),guidanceOptional="", guidanceIssueKey="",guidanceSameIssue=false,
                guidanceProgress = "", guidanceNeedsRecheck = true,
                guidanceRepeated = false,
                overlay = it.overlay.copy(grid = "none", targetPointNorm = null), moveHintText = "")
        }
    }

    private fun tryAcquireSceneDetect(): Boolean {
        synchronized(requestGate) {
            if (sceneDetectInFlight) return false
            sceneDetectInFlight = true
            return true
        }
    }

    private fun isSceneDetectBusy(): Boolean {
        synchronized(requestGate) {
            return sceneDetectInFlight
        }
    }

    private fun releaseAnalyzeRequest() {
        synchronized(requestGate) {
            analyzeInFlight = false
        }
    }

    private fun releaseSceneDetect() {
        synchronized(requestGate) {
            sceneDetectInFlight = false
        }
    }

    private fun statusByProvider(provider: GuideProvider, aiEnabled: Boolean): String {
        if (!aiEnabled) return "识别已关闭"
        return "云端分析可用"
    }

    private fun getOrCreateTtsSpeaker(): TtsSpeaker {
        val existing = ttsSpeaker
        if (existing != null) return existing
        return TtsSpeaker(application).also { ttsSpeaker = it }
    }

    private fun normalizeUiTipText(rawText: String): String =
        rawText.trim().take(60).ifBlank { "画面暂时看不清，请稍后重试" }

}
private data class AnalyzeFrameSnapshot(
    val bytes: ByteArray,
    val rotation: Int,
    val capturedAtMs: Long,
    val stable: Boolean,
    val stabilityScore: Float,
    val contextStamp: Long,
)
