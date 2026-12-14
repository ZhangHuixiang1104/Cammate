package com.liveaicapture.mvp.camera

import androidx.camera.core.ImageProxy

/** Samples the visible crop; filtering and decisions stay JVM-testable. */
class FrameStability {
    private val tracker = FrameSignalTracker()
    fun reset() = tracker.reset()

    fun observe(imageProxy: ImageProxy, nowMs: Long): FrameSignalTracker.Signal {
        val yPlane = imageProxy.planes.first()
        val buffer = yPlane.buffer.duplicate()
        val rowStride = yPlane.rowStride
        val pixelStride = yPlane.pixelStride.coerceAtLeast(1)
        val crop = imageProxy.cropRect
        val limit = buffer.limit()
        val gridW = 12
        val gridH = 9
        val signature = FloatArray(gridW * gridH)

        var idx = 0
        for (gy in 0 until gridH) {
            for (gx in 0 until gridW) {
                var value = 0f
                for (dy in 0..1) for (dx in 0..1) {
                    val col = (crop.left + (gx + .25f + dx * .5f) * crop.width() / gridW)
                        .toInt().coerceIn(crop.left, crop.right - 1)
                    val row = (crop.top + (gy + .25f + dy * .5f) * crop.height() / gridH)
                        .toInt().coerceIn(crop.top, crop.bottom - 1)
                    val offset = row * rowStride + col * pixelStride
                    value += if (offset in 0 until limit)
                        (buffer.get(offset).toInt() and 0xff) / 255f else .5f
                }
                signature[idx++] = value / 4
            }
        }

        return tracker.observe(signature, nowMs)
    }
}
