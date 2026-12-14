package com.liveaicapture.mvp.ui.support

import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import java.security.MessageDigest

/** Only known post media routes receive a thumbnail parameter. */
internal fun postPreviewUrl(value: String): String {
    val url = value.toHttpUrlOrNull() ?: return value
    if (!Regex("/community/posts/[0-9]+/image").matches(url.encodedPath)) return value
    return url.newBuilder().setQueryParameter("variant", "thumb_640").build().toString()
}

internal fun scopedImageKey(url: String, authorization: String): String {
    val digest = MessageDigest.getInstance("SHA-256").digest(authorization.toByteArray())
        .take(12).joinToString("") { "%02x".format(it) }
    return "$digest:$url"
}
