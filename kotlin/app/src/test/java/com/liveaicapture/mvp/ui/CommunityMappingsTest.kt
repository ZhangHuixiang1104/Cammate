package com.liveaicapture.mvp.ui

import com.liveaicapture.mvp.ui.community.buildAbsoluteImageUrl
import com.liveaicapture.mvp.ui.community.pruneDeletedPost
import com.liveaicapture.mvp.data.CommunityUiState
import com.liveaicapture.mvp.ui.preview.computeRotatedAspectRatio
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class CommunityMappingsTest {
    @Test fun imageUrlsPreserveRemoteUrlsAndJoinRelativePaths() {
        assertEquals("https://cdn.invalid/image.jpg", buildAbsoluteImageUrl("https://api.invalid", " https://cdn.invalid/image.jpg "))
        assertEquals("https://api.invalid/image/7", buildAbsoluteImageUrl("https://api.invalid/", "/image/7"))
    }

    @Test fun deletedPostClearsOnlyMatchingReferences() {
        val state = CommunityUiState(referencePostId = 7, publishRelayParentPostId = 9, publishStyleTemplatePostId = 7)
        val pruned = pruneDeletedPost(state, 7)
        assertNull(pruned.referencePostId)
        assertNull(pruned.publishStyleTemplatePostId)
        assertEquals(9, pruned.publishRelayParentPostId)
    }

    @Test fun rotationSwapsImageAxes() {
        assertEquals(4f / 3f, computeRotatedAspectRatio(400, 300, 0), 0.0001f)
        assertEquals(3f / 4f, computeRotatedAspectRatio(400, 300, 90), 0.0001f)
    }
}
