package com.liveaicapture.mvp.ui.components

/** Extreme panoramas/long screenshots stay whole instead of being cropped. */
fun photoAspect(width: Int?, height: Int?): Float =
    if (width != null && height != null && width > 0 && height > 0)
        (width.toFloat() / height).coerceIn(.55f, 1.9f) else 1f
