package com.liveaicapture.mvp.ui
import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.ImageCapture
import androidx.camera.view.PreviewView
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.Observer
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.liveaicapture.mvp.ui.features.camera.*
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import kotlin.math.max
import kotlin.math.min
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CameraScreen(
    viewModel: MainViewModel,
    backToCapture: () -> Unit,
    openRetouch: () -> Unit,
    openFeedback: () -> Unit,
) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val scope = rememberCoroutineScope()
    val uiState by viewModel.uiState.collectAsStateWithLifecycle()
    val auth by viewModel.authUiState.collectAsStateWithLifecycle()
    var referenceToken by remember{mutableStateOf("")}
    LaunchedEffect(auth.user?.id,auth.authenticated){referenceToken=if(auth.authenticated)com.liveaicapture.mvp.data.SessionRepository(context.applicationContext).readSession().bearerToken else ""}
    val rollDegrees = rememberDeviceRollDegrees()
    val galleryPicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.GetContent(),
    ) { uri ->
        uri?.toString()?.let { viewModel.onGalleryPhotoSelected(it);openRetouch() }
    }

    var hasCameraPermission by remember {
        mutableStateOf(
            ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
                android.content.pm.PackageManager.PERMISSION_GRANTED,
        )
    }

    val permissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission(),
    ) { granted ->
        hasCameraPermission = granted
    }

    LaunchedEffect(Unit) {
        if (!hasCameraPermission) {
            permissionLauncher.launch(Manifest.permission.CAMERA)
        }
    }

    val analysisExecutor: ExecutorService = remember { Executors.newSingleThreadExecutor() }
    var imageCapture by remember { mutableStateOf<ImageCapture?>(null) }
    var activeCamera by remember { mutableStateOf<androidx.camera.core.Camera?>(null) }
    var lens by rememberSaveable { mutableStateOf(CameraLens.BACK) }
    var flash by rememberSaveable { mutableStateOf(FlashMode.OFF) }
    var timerSec by rememberSaveable { mutableIntStateOf(0) }
    var zoomRatio by rememberSaveable { mutableFloatStateOf(1f) }
    var minZoomRatio by rememberSaveable { mutableFloatStateOf(0.5f) }
    var maxZoomRatio by rememberSaveable { mutableFloatStateOf(5f) }
    var exposureIndex by rememberSaveable { mutableIntStateOf(0) }
    var minExposureIndex by rememberSaveable { mutableIntStateOf(0) }
    var maxExposureIndex by rememberSaveable { mutableIntStateOf(0) }
    var exposureStepEv by rememberSaveable { mutableFloatStateOf(1f) }
    var torchEnabled by rememberSaveable { mutableStateOf(false) }
    var hasFlashUnit by rememberSaveable { mutableStateOf(false) }
    var activeSheet by rememberSaveable { mutableStateOf<CameraSettingSheet?>(null) }
    var aiPanelDetailed by rememberSaveable { mutableStateOf(false) }
    var flashMenuExpanded by rememberSaveable { mutableStateOf(false) }
    var countdown by remember { mutableIntStateOf(0) }
    var captureJob by remember { mutableStateOf<Job?>(null) }
    var showRecentPhoto by remember { mutableStateOf(false) }
    var captureBusy by remember { mutableStateOf(false) }

    DisposableEffect(Unit) {
        viewModel.onCameraSessionEntered()
        onDispose {
            viewModel.onCameraSessionExited()
            captureJob?.cancel()
            analysisExecutor.shutdown()
        }
    }

    DisposableEffect(lifecycleOwner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_PAUSE || event == Lifecycle.Event.ON_STOP) {
                captureJob?.cancel()
                captureJob = null
                countdown = 0
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose {
            lifecycleOwner.lifecycle.removeObserver(observer)
        }
    }

    LaunchedEffect(activeCamera, zoomRatio, minZoomRatio, maxZoomRatio) {
        val camera = activeCamera ?: return@LaunchedEffect
        val safeZoom = zoomRatio.coerceIn(minZoomRatio, maxZoomRatio)
        if (safeZoom != zoomRatio) zoomRatio = safeZoom
        camera.cameraControl.setZoomRatio(safeZoom)
    }

    DisposableEffect(activeCamera, lifecycleOwner) {
        val camera = activeCamera
        if (camera == null) {
            onDispose { }
        } else {
            val zoomLiveData = camera.cameraInfo.zoomState
            val observer = Observer<androidx.camera.core.ZoomState> { zoomState ->
                val hwMin = zoomState.minZoomRatio
                val hwMax = zoomState.maxZoomRatio
                val uiMin = max(0.5f, hwMin)
                val rawUiMax = min(5f, hwMax)
                val uiMax = if (rawUiMax < uiMin) uiMin else rawUiMax
                minZoomRatio = uiMin
                maxZoomRatio = uiMax
                val safeZoom = zoomRatio.coerceIn(uiMin, uiMax)
                if (safeZoom != zoomRatio) {
                    zoomRatio = safeZoom
                }
            }
            zoomLiveData.observe(lifecycleOwner, observer)
            onDispose {
                zoomLiveData.removeObserver(observer)
            }
        }
    }

    LaunchedEffect(activeCamera, exposureIndex, minExposureIndex, maxExposureIndex) {
        val camera = activeCamera ?: return@LaunchedEffect
        if (maxExposureIndex <= minExposureIndex) return@LaunchedEffect
        val safeIndex = exposureIndex.coerceIn(minExposureIndex, maxExposureIndex)
        if (safeIndex != exposureIndex) exposureIndex = safeIndex
        val future=camera.cameraControl.setExposureCompensationIndex(safeIndex)
        future.addListener({
            runCatching { future.get() }.getOrNull()?.let { actual->
                if(activeCamera===camera)viewModel.onExposureChanged(actual)
            }
        },ContextCompat.getMainExecutor(context))
    }

    LaunchedEffect(activeCamera, torchEnabled, hasFlashUnit, lens) {
        val camera = activeCamera ?: return@LaunchedEffect
        val enabled = lens == CameraLens.BACK && hasFlashUnit && torchEnabled
        camera.cameraControl.enableTorch(enabled)
    }

    LaunchedEffect(flash) {
        if (flash != FlashMode.OFF && torchEnabled) {
            torchEnabled = false
        }
    }

    LaunchedEffect(torchEnabled) {
        if (torchEnabled && flash != FlashMode.OFF) {
            flash = FlashMode.OFF
        }
    }

    androidx.activity.compose.BackHandler(activeSheet != null || aiPanelDetailed) {
        activeSheet = null
        aiPanelDetailed = false
    }
    CameraScreenContent(
        state = CameraPresentationState(
        uiState = uiState,
        rollDegrees = rollDegrees,
        hasCameraPermission = hasCameraPermission,
        lens = lens,
        flash = flash,
        torchEnabled = torchEnabled,
        hasFlashUnit = hasFlashUnit,
        zoomRatio = zoomRatio,
        exposureIndex = exposureIndex,
        minExposureIndex = minExposureIndex,
        maxExposureIndex = maxExposureIndex,
        exposureStepEv = exposureStepEv,
        minZoomRatio = minZoomRatio,
        maxZoomRatio = maxZoomRatio,
        timerSec = timerSec,
        countdown = countdown,
        imageCaptureReady = imageCapture != null,
        aiPanelDetailed = aiPanelDetailed,
        flashMenuExpanded = flashMenuExpanded,
        activeSheet = activeSheet,
        captureBusy = captureBusy,
        referenceToken = referenceToken,
        ),
        actions = CameraActions(
        onDismissSettings = { activeSheet = null },
        onToggleAi = { viewModel.setAiEnabled(!uiState.aiEnabled) },
        onBack = backToCapture,
        onRequestPermission = { permissionLauncher.launch(Manifest.permission.CAMERA) },
        onToggleAiPanel = { aiPanelDetailed = !aiPanelDetailed },
        onDismissFlashMenu = { flashMenuExpanded = false },
        onOpenFlashMenu = { flashMenuExpanded = true },
        onFlashOff = {
            flash = FlashMode.OFF
            torchEnabled = false
            flashMenuExpanded = false
        },
        onFlashOn = {
            flash = FlashMode.ON
            torchEnabled = false
            flashMenuExpanded = false
        },
        onTorchOn = {
            torchEnabled = true
            flash = FlashMode.OFF
            flashMenuExpanded = false
        },
        onShootingGoal = { viewModel.setShootingGoal(it) },
        onToggleAutoGuidance = { viewModel.setAutoGuidance(it) },
        onRequestAnalyze = { viewModel.requestAiAnalyze() },
        onRefineGuidance = { viewModel.requestRefinedGuidance() },
        onCompareReference = { viewModel.compareShootingReference() },
        onClearReference = { viewModel.clearShootingReference() },
        onOpenExposure = {
            activeSheet = if (activeSheet == CameraSettingSheet.EXPOSURE) null else CameraSettingSheet.EXPOSURE
        },
        onOpenZoom = {
            activeSheet = if (activeSheet == CameraSettingSheet.ZOOM) null else CameraSettingSheet.ZOOM
        },
        onOpenTimer = {
            activeSheet = if (activeSheet == CameraSettingSheet.TIMER) null else CameraSettingSheet.TIMER
        },
        onTimerSecChange = { timerSec = it },
        onZoomRatioChange = { zoomRatio = it },
        onExposureIndexChange = { exposureIndex = it },
        onSelectCaptureMode = { mode -> viewModel.updateCaptureMode(mode) },
        onOpenGallery = { galleryPicker.launch("image/*") },
        onReviewPhoto = { showRecentPhoto = true },
        onSwitchLens = {
            val nextLens = if (lens == CameraLens.BACK) CameraLens.FRONT else CameraLens.BACK
            lens = nextLens
            if (nextLens == CameraLens.FRONT) {
                flash = FlashMode.OFF
                torchEnabled = false
            }
        },
        onCapture = {
            if (captureJob == null) {
                captureJob = scope.launch {
                    if (timerSec > 0) {
                        for (left in timerSec downTo 1) {
                            countdown = left
                            delay(1000)
                        }
                    }
                    countdown = 0
                    captureBusy = true
                    try {
                        val uriString=capturePhotoAwait(context,imageCapture,flash,lens)
                        if(uriString!=null)viewModel.onPhotoCaptured(uriString)
                    } finally { captureBusy=false }
                    countdown = 0
                }.also { job ->
                    job.invokeOnCompletion {
                        captureJob = null
                        countdown = 0
                    }
                }
            }
        },
        ),
        previewContent = {
            if (hasCameraPermission) {
                key(lens) {
                    val previewView = remember {
                        PreviewView(context).apply {
                            scaleType = PreviewView.ScaleType.FILL_CENTER
                            // TextureView respects Compose clipping and keeps preview below controls.
                            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
                        }
                    }
                    DisposableEffect(previewView, lifecycleOwner) {
                        val release = bindUseCases(
                            context = context,
                            lifecycleOwner = lifecycleOwner,
                            previewView = previewView,
                            analysisExecutor = analysisExecutor,
                            lens = lens,
                            flashMode = flash,
                            onAnalyze = { imageProxy, actualLens ->
                                viewModel.onFrame(
                                    imageProxy = imageProxy,
                                    lensFacing = if (actualLens == CameraLens.FRONT) "front" else "back",
                                )
                            },
                            onImageCaptureReady = { capture -> imageCapture = capture },
                            onCameraReady = { camera, actualLens ->
                                activeCamera = camera
                                if (camera != null) {
                                    lens = actualLens
                                    hasFlashUnit = camera.cameraInfo.hasFlashUnit()
                                    if (!hasFlashUnit || actualLens == CameraLens.FRONT) {
                                        flash = FlashMode.OFF
                                        torchEnabled = false
                                    }

                                    val exposureState = camera.cameraInfo.exposureState
                                    minExposureIndex = exposureState.exposureCompensationRange.lower
                                    maxExposureIndex = exposureState.exposureCompensationRange.upper
                                    exposureStepEv = exposureState.exposureCompensationStep.toFloat()
                                    exposureIndex = exposureIndex.coerceIn(minExposureIndex, maxExposureIndex)
                                }
                            },
                        )
                        onDispose { release() }
                    }
                    AndroidView(
                        modifier = Modifier.fillMaxSize().clipToBounds(),
                        factory = { previewView },
                    )
                    CameraFocusSupport(previewView,activeCamera) { zoomRatio=it }
                }
                CameraOverlay(state = uiState.overlay, rollDegrees = rollDegrees)
            }
        },
    )

    if(showRecentPhoto && uiState.lastPhotoUri!=null) {
        CameraPhotoReview(uiState.lastPhotoUri!!,
            onDismiss={showRecentPhoto=false},
            onEdit={showRecentPhoto=false;openRetouch()},
            onChoose={showRecentPhoto=false;galleryPicker.launch("image/*")})
    }

}
