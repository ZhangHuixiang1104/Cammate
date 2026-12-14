package com.liveaicapture.mvp.ui.features.camera
import android.content.ContentValues
import android.content.Context
import android.os.Build
import android.provider.MediaStore
import android.util.Log
import android.util.Size
import android.widget.Toast
import androidx.camera.core.*
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.ExecutorService
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resume
internal fun bindUseCases(
    context: Context,
    lifecycleOwner: androidx.lifecycle.LifecycleOwner,
    previewView: PreviewView,
    analysisExecutor: ExecutorService,
    lens: CameraLens,
    flashMode: FlashMode,
    onAnalyze: (androidx.camera.core.ImageProxy, CameraLens) -> Unit,
    onImageCaptureReady: (ImageCapture?) -> Unit,
    onCameraReady: (androidx.camera.core.Camera?, CameraLens) -> Unit,
): () -> Unit {
    val tag = "CamMate"
    val preview = Preview.Builder().build().also {
        it.surfaceProvider = previewView.surfaceProvider
    }
    val imageCapture = ImageCapture.Builder()
        .setCaptureMode(ImageCapture.CAPTURE_MODE_MAXIMIZE_QUALITY)
        .setFlashMode(flashMode.imageCaptureMode)
        .build()
    val imageAnalysis = ImageAnalysis.Builder()
        .setResolutionSelector(
            ResolutionSelector.Builder()
                .setResolutionStrategy(
                    ResolutionStrategy(
                        Size(1280, 720),
                        ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER,
                    ),
                )
                .build(),
        )
        .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
        .build()
    var disposed = false
    var cameraProvider: ProcessCameraProvider? = null

    fun bind() {
        val provider = cameraProvider ?: return
        // Bind all use cases to the same measured FILL viewport, keeping saved crop and preview aligned.
        val viewPort = previewView.viewPort ?: return
        if (disposed || lifecycleOwner.lifecycle.currentState == Lifecycle.State.DESTROYED) return
        onImageCaptureReady(null)
        onCameraReady(null, lens)
        preview.targetRotation = viewPort.rotation
        imageCapture.targetRotation = viewPort.rotation
        imageAnalysis.targetRotation = viewPort.rotation
        val useCases = UseCaseGroup.Builder()
            .setViewPort(viewPort)
            .addUseCase(preview)
            .addUseCase(imageCapture)
            .addUseCase(imageAnalysis)
            .build()

        fun bindCamera(actualLens: CameraLens) {
            provider.unbind(preview, imageCapture, imageAnalysis)
            imageAnalysis.setAnalyzer(analysisExecutor) { imageProxy ->
                try {
                    onAnalyze(imageProxy, actualLens)
                } catch (error: Exception) {
                    Log.e(tag, "[camera.analyze] 帧处理失败", error)
                } finally {
                    imageProxy.close()
                }
            }
            val selector = if (actualLens == CameraLens.FRONT) {
                CameraSelector.DEFAULT_FRONT_CAMERA
            } else {
                CameraSelector.DEFAULT_BACK_CAMERA
            }
            val camera = provider.bindToLifecycle(lifecycleOwner, selector, useCases)
            onImageCaptureReady(imageCapture)
            onCameraReady(camera, actualLens)
        }

        try {
            bindCamera(lens)
        } catch (error: Exception) {
            Log.e(tag, "[camera.bind] 主摄像头绑定失败，尝试回退", error)
            if (lens == CameraLens.FRONT) {
                try {
                    bindCamera(CameraLens.BACK)
                    Toast.makeText(context, "前置相机不可用，已切换后置", Toast.LENGTH_SHORT).show()
                } catch (fallbackError: Exception) {
                    Log.e(tag, "[camera.bind] 前置回退后置失败", fallbackError)
                    Toast.makeText(context, "相机初始化失败，请重试", Toast.LENGTH_SHORT).show()
                }
            } else {
                Toast.makeText(context, "相机初始化失败，请重试", Toast.LENGTH_SHORT).show()
            }
        }
    }

    val layoutListener = android.view.View.OnLayoutChangeListener { _, left, top, right, bottom, oldLeft, oldTop, oldRight, oldBottom ->
        if (right - left != oldRight - oldLeft || bottom - top != oldBottom - oldTop) bind()
    }
    previewView.addOnLayoutChangeListener(layoutListener)
    val providerFuture = ProcessCameraProvider.getInstance(context)
    providerFuture.addListener(
        {
            if (!disposed) {
                try {
                    cameraProvider = providerFuture.get()
                    bind()
                } catch (error: Exception) {
                    Log.e(tag, "[camera.bind] 相机初始化失败", error)
                    Toast.makeText(context, "相机初始化失败，请重试", Toast.LENGTH_SHORT).show()
                }
            }
        },
        ContextCompat.getMainExecutor(context),
    )
    return {
        disposed = true
        previewView.removeOnLayoutChangeListener(layoutListener)
        imageAnalysis.clearAnalyzer()
        cameraProvider?.unbind(preview, imageCapture, imageAnalysis)
        onImageCaptureReady(null)
        onCameraReady(null, lens)
    }
}

internal fun capturePhoto(
    context: Context,
    imageCapture: ImageCapture?,
    flashMode: FlashMode,
    lens: CameraLens,
    onSaved: (String?) -> Unit,
) {
    val tag = "CamMate"
    val capture = imageCapture ?: return
    capture.flashMode = flashMode.imageCaptureMode

    val fileName = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())
    val contentValues = ContentValues().apply {
        put(MediaStore.MediaColumns.DISPLAY_NAME, "CamMate_$fileName")
        put(MediaStore.MediaColumns.MIME_TYPE, "image/jpeg")
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/CamMate")
        }
    }

    val metadata = ImageCapture.Metadata().apply {
        // Make front-camera captures consistent with what users see in preview.
        isReversedHorizontal = lens == CameraLens.FRONT
    }
    val outputOptions = ImageCapture.OutputFileOptions.Builder(
        context.contentResolver,
        MediaStore.Images.Media.EXTERNAL_CONTENT_URI,
        contentValues,
    )
        .setMetadata(metadata)
        .build()

    capture.takePicture(
        outputOptions,
        ContextCompat.getMainExecutor(context),
        object : ImageCapture.OnImageSavedCallback {
            override fun onImageSaved(outputFileResults: ImageCapture.OutputFileResults) {
                onSaved(outputFileResults.savedUri?.toString())
                Toast.makeText(context, "已保存到系统相册", Toast.LENGTH_SHORT).show()
            }

            override fun onError(exception: ImageCaptureException) {
                Log.e(tag, "[camera.capture] 拍照失败", exception)
                Toast.makeText(context, "拍照失败，请稍后重试", Toast.LENGTH_SHORT).show()
                onSaved(null)
            }
        },
    )
}

/** Keep the shutter busy until CameraX has actually finished saving. */
internal suspend fun capturePhotoAwait(context: Context, imageCapture: ImageCapture?, flashMode: FlashMode,
    lens: CameraLens): String? = suspendCancellableCoroutine { continuation ->
    if(imageCapture==null) { continuation.resume(null);return@suspendCancellableCoroutine }
    capturePhoto(context,imageCapture,flashMode,lens) { uri ->
        if(continuation.isActive)continuation.resume(uri)
    }
}
