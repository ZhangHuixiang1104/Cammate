package com.liveaicapture.mvp.ui

import com.liveaicapture.mvp.ui.support.postPreviewUrl
import com.liveaicapture.mvp.ui.support.scopedImageKey
import org.junit.Assert.*
import org.junit.Test

class PostImagePolicyTest {
    @Test fun onlyPostImagesReceiveThumbnailParameters() {
        assertEquals("https://example.test/community/posts/12/image?variant=thumb_640",
            postPreviewUrl("https://example.test/community/posts/12/image"))
        assertEquals("content://photos/12", postPreviewUrl("content://photos/12"))
        assertEquals("https://example.test/private.jpg", postPreviewUrl("https://example.test/private.jpg"))
    }
    @Test fun accountsAndServersCannotShareImageCacheKeys() {
        val url = "https://example.test/community/posts/1/image"
        assertNotEquals(scopedImageKey(url, "Bearer a"), scopedImageKey(url, "Bearer b"))
        assertFalse(scopedImageKey(url, "Bearer a").contains("Bearer a"))
    }
    @Test fun privilegedAgentActionsRequireTrustedPageAndRestrictedParameters() {
        val server = "https://49.232.157.127"
        assertEquals(12, trustedAgentAction("cammate://save/12", "$server/agent/ui#app", server)?.jobId)
        assertNull(trustedAgentAction("cammate://save/12", "https://evil.test/agent/ui", server))
        assertNull(trustedAgentAction("cammate://save/-1", "$server/agent/ui", server))
        assertNull(trustedAgentAction("cammate://save/12?token=x", "$server/agent/ui", server))
        assertNull(trustedAgentAction("cammate://execute/12", "$server/agent/ui", server))
    }
}
