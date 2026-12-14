package com.liveaicapture.mvp.ui.features.camera

import android.util.Base64
import com.liveaicapture.mvp.data.AnalyzeEvent
import com.liveaicapture.mvp.data.CameraUiState
import com.liveaicapture.mvp.data.SceneType
import com.liveaicapture.mvp.network.AnalyzeApiClient
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.update

/** One bounded single-image cloud request; no frame scheduling or photo navigation. */
internal class CameraGuidanceRequest(
    private val _uiState:MutableStateFlow<CameraUiState>,
    private val liveGuidance:com.liveaicapture.mvp.camera.LiveGuidancePolicy,
    private val active:()->Boolean, private val lens:()->String, private val token:()->String,
    private val exposure:()->Int, private val generation:()->Long, private val onEvent:(AnalyzeEvent)->Unit,
    private val onError:(String,Throwable?,String)->Unit,
) {
    private val analyzeApiClient=AnalyzeApiClient()
    private val cameraActive get()=active()
    private val latestLensFacing get()=lens()
    private val bearerToken get()=token()
    private val sessionGeneration get()=generation()
    private fun logClientError(scope:String,throwable:Throwable?,userHint:String)=onError(scope,throwable,userHint)
    suspend fun run(
        settings: com.liveaicapture.mvp.data.AppSettings,
        jpegBytes: ByteArray,
        rotationDegrees: Int,
        stable: Boolean,
        stabilityScore: Float,
        fallbackScene: SceneType,
        previousTipText: String,
        recentTipTexts: List<String>,
        frameContextStamp: Long,
        refine:Boolean=false,
    ): String {
        val imageBase64 = Base64.encodeToString(jpegBytes, Base64.NO_WRAP)
        val overlaySnapshot = _uiState.value.overlay
        val requestToken = bearerToken
        val requestGeneration = sessionGeneration
        val guidanceStamp = frameContextStamp
        if (!liveGuidance.accepts(guidanceStamp, 0, 18000)) return "画面已更新，等待下一轮观察"
        val guidanceStartedAt = System.currentTimeMillis()
        val requestJob = currentCoroutineContext()[Job]
        try {
            var receivedUiEvent = false
            var analysisError: String? = null
            analyzeApiClient.analyze(
                serverUrl = settings.serverUrl,
                bearerToken = requestToken,
                imageBase64 = imageBase64,
                rotationDegrees = rotationDegrees,
                lensFacing = latestLensFacing,
                exposureCompensation = exposure(),
                captureMode = settings.captureMode.raw,
                sceneHint = fallbackScene.raw,
                previousTipText = previousTipText,
                recentTipTexts = recentTipTexts,
                subjectCenter = overlaySnapshot.subjectCenterNorm,
                subjectBbox = overlaySnapshot.bboxNorm,
                shootingGoal = _uiState.value.shootingGoal,
                previousObservation = _uiState.value.guidanceObservation,
                guidanceState = _uiState.value.guidanceState,
                guidanceIntent=if(refine) "refine" else "balanced",
                frameStable = stable,
                stabilityScore = stabilityScore,
                onRawLine = { line ->
                    requestJob?.ensureActive()
                    if (requestGeneration != sessionGeneration) throw CancellationException("Session changed")
                    if (settings.debugEnabled) {
                        _uiState.update { state ->
                            val merged = listOf(state.debugRaw, line).filter { it.isNotBlank() }
                                .takeLast(8)
                                .joinToString("\n")
                            state.copy(debugRaw = merged.takeLast(4000))
                        }
                    }
                },
                onEvent = { event ->
                    requestJob?.ensureActive()
                    if (requestGeneration != sessionGeneration) throw CancellationException("Session changed")
                    if (!cameraActive || !_uiState.value.aiEnabled || !liveGuidance.accepts(guidanceStamp, System.currentTimeMillis() - guidanceStartedAt, 18000)) {
                        throw CancellationException("画面已变化，忽略旧建议")
                    }
                    if (event is AnalyzeEvent.Scene || event is AnalyzeEvent.Target) return@analyze
                    if (event is AnalyzeEvent.Ui) {
                        receivedUiEvent = true
                    }
                    if (event is AnalyzeEvent.Error) analysisError = event.text
                    onEvent(event)
                },
            )
            analysisError?.let { return it }
            if (!receivedUiEvent) {
                logClientError(
                    scope = "analyze.cloud.no_ui",
                    throwable = null,
                    userHint = "云端未返回文本建议",
                )
                _uiState.update {
                    it.copy(
                        tipText = "云端未返回新建议，请重试",
                        tipLevel = "warn",
                    )
                }
                return "云端未返回新建议"
            }
            return "云端建议已更新"
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (e: Exception) {
            logClientError(
                scope = "analyze.cloud.exception",
                throwable = e,
                userHint = "云端连接失败",
            )
            _uiState.update {
                it.copy(
                    tipText = "云端连接失败，请检查网络后重试",
                    tipLevel = "warn",
                )
            }
            return "云端连接失败"
        }
    }

}
