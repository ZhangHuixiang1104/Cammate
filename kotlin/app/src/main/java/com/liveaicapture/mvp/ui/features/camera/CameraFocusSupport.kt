package com.liveaicapture.mvp.ui.features.camera

import android.view.GestureDetector
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import androidx.camera.core.Camera
import androidx.camera.core.FocusMeteringAction
import androidx.camera.view.PreviewView
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.delay

/** CameraX's metering factory handles the preview crop and rotation. No second camera owner. */
@Composable
internal fun CameraFocusSupport(preview:PreviewView,camera:Camera?,onZoom:(Float)->Unit) {
    var point by remember { mutableStateOf<Offset?>(null) }
    var focused by remember { mutableStateOf(false) }
    val latestZoom by rememberUpdatedState(onZoom)
    LaunchedEffect(point) { if(point!=null) { delay(2000);point=null } }
    DisposableEffect(preview,camera) {
        var disposed=false
        val scale=ScaleGestureDetector(preview.context,object:ScaleGestureDetector.SimpleOnScaleGestureListener() {
            override fun onScale(detector:ScaleGestureDetector):Boolean {
                val zoom=camera?.cameraInfo?.zoomState?.value ?: return false
                latestZoom((zoom.zoomRatio*detector.scaleFactor).coerceIn(zoom.minZoomRatio,zoom.maxZoomRatio))
                return true
            }
        })
        val gesture=GestureDetector(preview.context,object:GestureDetector.SimpleOnGestureListener() {
            override fun onDown(event:MotionEvent)=true
            override fun onSingleTapConfirmed(event:MotionEvent):Boolean {
                val active=camera ?: return false
                point=Offset(event.x,event.y);focused=false
                val metering=preview.meteringPointFactory.createPoint(event.x,event.y)
                val action=FocusMeteringAction.Builder(metering,FocusMeteringAction.FLAG_AF or FocusMeteringAction.FLAG_AE)
                    .setAutoCancelDuration(3,TimeUnit.SECONDS).build()
                val future=active.cameraControl.startFocusAndMetering(action)
                future.addListener({ if(!disposed)focused=runCatching{future.get().isFocusSuccessful}.getOrDefault(false) },
                    ContextCompat.getMainExecutor(preview.context))
                preview.performClick();return true
            }
        })
        preview.setOnTouchListener { _,event ->
            scale.onTouchEvent(event)
            if(!scale.isInProgress)gesture.onTouchEvent(event)
            true
        }
        onDispose { disposed=true;preview.setOnTouchListener(null) }
    }
    Canvas(Modifier.fillMaxSize()) {
        point?.let { drawCircle(if(focused)Color(0xFFB7DFA4) else Color.White,26.dp.toPx(),it,style=Stroke(2.dp.toPx())) }
    }
}
