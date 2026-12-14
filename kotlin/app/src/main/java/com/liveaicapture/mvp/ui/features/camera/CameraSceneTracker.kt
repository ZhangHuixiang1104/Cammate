package com.liveaicapture.mvp.ui.features.camera

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import com.liveaicapture.mvp.data.CameraUiState
import com.liveaicapture.mvp.data.CaptureMode
import com.liveaicapture.mvp.data.SceneType
import com.liveaicapture.mvp.network.SceneDetectResult
import com.liveaicapture.mvp.ui.preview.blendOffset
import com.liveaicapture.mvp.ui.preview.blendRect
import com.liveaicapture.mvp.ui.preview.offsetDistance
import com.liveaicapture.mvp.ui.preview.rectArea
import com.liveaicapture.mvp.ui.preview.buildMoveHintText
import kotlin.math.max
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.update

/** Scene label selection and overlay smoothing; no cloud guidance or camera ownership. */
internal class CameraSceneTracker(private val _uiState: MutableStateFlow<CameraUiState>) {
    companion object {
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
    var sceneFastDetectUntilMs=0L
    private var pendingSceneSwitch: SceneType? = null
    private var pendingSceneSwitchVotes=0
    private var pendingSubjectJumpCenter: Offset? = null
    private var pendingSubjectJumpVotes=0
    fun reset() {
        sceneFastDetectUntilMs=0;pendingSceneSwitch=null;pendingSceneSwitchVotes=0
        pendingSubjectJumpCenter=null;pendingSubjectJumpVotes=0
    }
    fun apply(classified: SceneDetectResult) {
        val now = System.currentTimeMillis()
        _uiState.update { state ->
            val incomingScene = classified.scene
            val incomingConfidence = classified.confidence.coerceIn(0f, 1f)
            val decision = decideSceneForPreview(
                state = state,
                incomingScene = incomingScene,
                incomingConfidence = incomingConfidence,
            )
            if (decision.switched) {
                sceneFastDetectUntilMs = max(
                    sceneFastDetectUntilMs,
                    now + SCENE_SWITCH_BOOST_WINDOW_MS,
                )
            }

            val sceneForSubject = if (decision.acceptIncomingOverlay) incomingScene else decision.scene
            val confidenceForSubject = if (decision.acceptIncomingOverlay) incomingConfidence else decision.confidence
            val suppressSubject = shouldSuppressSubjectOverlay(
                scene = sceneForSubject,
                sceneConfidence = confidenceForSubject,
                bbox = classified.bbox,
            )
            var incomingBox = if (decision.acceptIncomingOverlay && !suppressSubject) classified.bbox else null
            var incomingCenter = if (decision.acceptIncomingOverlay && !suppressSubject) classified.center else null

            val previousCenter = state.overlay.subjectCenterNorm
            if (state.frameStable && previousCenter != null && incomingCenter != null) {
                val shift = offsetDistance(previousCenter, incomingCenter)
                if (shift <= 0.018f) {
                    // Ignore tiny jitter while frame is stable.
                    incomingCenter = previousCenter
                } else if (shift >= 0.12f) {
                    val confidenceGain = incomingConfidence - state.sceneConfidence.coerceIn(0f, 1f)
                    val sameJump = pendingSubjectJumpCenter?.let { offsetDistance(it, incomingCenter!!) <= 0.04f } ?: false
                    pendingSubjectJumpVotes = if (sameJump) pendingSubjectJumpVotes + 1 else 1
                    pendingSubjectJumpCenter = incomingCenter
                    val acceptJump = confidenceGain >= 0.16f || pendingSubjectJumpVotes >= 2
                    if (!acceptJump) {
                        // A sudden jump needs a second consistent frame to avoid random drifting.
                        incomingCenter = previousCenter
                        incomingBox = state.overlay.bboxNorm
                    } else {
                        pendingSubjectJumpCenter = null
                        pendingSubjectJumpVotes = 0
                    }
                } else {
                    pendingSubjectJumpCenter = null
                    pendingSubjectJumpVotes = 0
                }
            } else if (!state.frameStable) {
                pendingSubjectJumpCenter = null
                pendingSubjectJumpVotes = 0
            }

            val blendedBox = blendRect(
                previous = state.overlay.bboxNorm,
                incoming = incomingBox,
                alpha = 0.65f,
            )
            val blendedCenter = blendOffset(
                previous = state.overlay.subjectCenterNorm,
                incoming = incomingCenter,
                alpha = 0.65f,
            )
            val nextBox = when {
                incomingBox == null -> null
                else -> blendedBox ?: state.overlay.bboxNorm
            }
            val nextCenter = when {
                incomingCenter == null -> null
                else -> blendedCenter ?: state.overlay.subjectCenterNorm
            }
            val nextOverlay = state.overlay.copy(
                bboxNorm = nextBox,
                subjectCenterNorm = nextCenter,
            )
            state.copy(
                detectedScene = decision.scene,
                sceneConfidence = decision.confidence,
                overlay = nextOverlay,
                moveHintText = buildMoveHintText(
                    bbox = nextOverlay.bboxNorm,
                    targetPoint = nextOverlay.targetPointNorm,
                    subjectCenter = nextOverlay.subjectCenterNorm,
                ),
            )
        }
    }

    private fun decideSceneForPreview(
        state: CameraUiState,
        incomingScene: SceneType,
        incomingConfidence: Float,
    ): SceneDecision {
        val currentScene = state.detectedScene
        val currentConfidence = state.sceneConfidence.coerceIn(0f, 1f)
        val lockedScene = lockedSceneByCaptureMode(state.settings.captureMode)
        if (lockedScene != null) {
            pendingSceneSwitch = null
            pendingSceneSwitchVotes = 0
            return SceneDecision(
                scene = lockedScene,
                confidence = incomingConfidence,
                acceptIncomingOverlay = true,
                switched = lockedScene != currentScene,
            )
        }

        if (incomingScene == currentScene) {
            pendingSceneSwitch = null
            pendingSceneSwitchVotes = 0
            val mergedConfidence = if (currentConfidence <= 0f) {
                incomingConfidence
            } else {
                (currentConfidence * 0.32f + incomingConfidence * 0.68f).coerceIn(0f, 1f)
            }
            return SceneDecision(
                scene = currentScene,
                confidence = mergedConfidence,
                acceptIncomingOverlay = true,
                switched = false,
            )
        }

        val nearCurrent = incomingConfidence + 0.04f >= currentConfidence
        pendingSceneSwitchVotes = if (pendingSceneSwitch == incomingScene && nearCurrent) {
            pendingSceneSwitchVotes + 1
        } else {
            1
        }
        pendingSceneSwitch = incomingScene

        val strongSwitch = incomingConfidence >= 0.72f
        val weakCurrent = currentConfidence <= 0.46f && incomingConfidence >= 0.50f
        val streakSwitch = pendingSceneSwitchVotes >= 2 && incomingConfidence >= 0.52f && nearCurrent
        val shouldSwitch = strongSwitch || weakCurrent || streakSwitch

        if (shouldSwitch) {
            pendingSceneSwitch = null
            pendingSceneSwitchVotes = 0
            return SceneDecision(
                scene = incomingScene,
                confidence = incomingConfidence,
                acceptIncomingOverlay = true,
                switched = true,
            )
        }

        val softenedConfidence = max(currentConfidence * 0.95f, incomingConfidence * 0.88f).coerceIn(0f, 1f)
        return SceneDecision(
            scene = currentScene,
            confidence = softenedConfidence,
            acceptIncomingOverlay = false,
            switched = false,
        )
    }

    private fun lockedSceneByCaptureMode(mode: CaptureMode): SceneType? {
        return when (mode) {
            CaptureMode.AUTO -> null
            CaptureMode.PORTRAIT -> SceneType.PORTRAIT
            CaptureMode.GENERAL -> SceneType.GENERAL
            CaptureMode.FOOD -> SceneType.FOOD
        }
    }

private fun shouldSuppressSubjectOverlay(
        scene: SceneType,
        sceneConfidence: Float,
        bbox: Rect?,
    ): Boolean {
        val area = rectArea(bbox)
        if (bbox == null) return true
        if (area < GLOBAL_SUBJECT_MIN_AREA) return true
        return scene == SceneType.GENERAL &&
            sceneConfidence < GENERAL_SUBJECT_MIN_CONFIDENCE &&
            area < GENERAL_SUBJECT_MIN_AREA
    }

    private data class SceneDecision(
        val scene: SceneType,
        val confidence: Float,
        val acceptIncomingOverlay: Boolean,
        val switched: Boolean,
    )
}
