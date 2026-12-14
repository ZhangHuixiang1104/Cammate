package com.liveaicapture.mvp.ui.features.camera

import androidx.camera.core.ImageCapture
import com.liveaicapture.mvp.data.CameraUiState
import com.liveaicapture.mvp.data.CaptureMode

internal enum class CameraLens { BACK, FRONT }
internal enum class FlashMode(val label: String,val imageCaptureMode: Int) {
    OFF("关闭",ImageCapture.FLASH_MODE_OFF), AUTO("自动",ImageCapture.FLASH_MODE_AUTO), ON("开启",ImageCapture.FLASH_MODE_ON)
}
internal enum class CameraSettingSheet { FLASH, ZOOM, EXPOSURE, TIMER }

/** Immutable presentation snapshot. Camera/session ownership stays in CameraScreen. */
internal data class CameraPresentationState(
    val uiState: CameraUiState, val rollDegrees: Float, val hasCameraPermission: Boolean,
    val lens: CameraLens, val flash: FlashMode, val torchEnabled: Boolean,val hasFlashUnit: Boolean,
    val zoomRatio: Float,val exposureIndex: Int,val minExposureIndex: Int,val maxExposureIndex: Int,
    val exposureStepEv: Float,val minZoomRatio: Float,val maxZoomRatio: Float,val timerSec: Int,
    val countdown: Int,val imageCaptureReady: Boolean,val aiPanelDetailed: Boolean,
    val flashMenuExpanded: Boolean,val activeSheet: CameraSettingSheet?,
    val captureBusy: Boolean = false,
    val referenceToken:String="",
)

internal data class CameraActions(
    val onBack: () -> Unit,val onRequestPermission: () -> Unit,val onToggleAiPanel: () -> Unit,
    val onDismissFlashMenu: () -> Unit,val onOpenFlashMenu: () -> Unit,
    val onFlashOff: () -> Unit,val onFlashOn: () -> Unit,val onTorchOn: () -> Unit,
    val onShootingGoal: (String) -> Unit,
    val onToggleAutoGuidance: (Boolean) -> Unit,
    val onRequestAnalyze: () -> Unit,val onOpenExposure: () -> Unit,val onOpenZoom: () -> Unit,
    val onOpenTimer: () -> Unit,val onTimerSecChange: (Int) -> Unit,val onZoomRatioChange: (Float) -> Unit,
    val onExposureIndexChange: (Int) -> Unit,val onSelectCaptureMode: (CaptureMode) -> Unit,
    val onOpenGallery: () -> Unit,val onSwitchLens: () -> Unit,val onCapture: () -> Unit,
    val onDismissSettings: () -> Unit,val onToggleAi: () -> Unit,
    val onReviewPhoto: () -> Unit = {},
    val onRefineGuidance: () -> Unit = {},
    val onCompareReference:()->Unit = {},
    val onClearReference:()->Unit = {},
)
