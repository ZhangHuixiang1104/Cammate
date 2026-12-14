package com.liveaicapture.mvp.ui

import com.liveaicapture.mvp.data.CommunityUiState
import com.liveaicapture.mvp.ui.features.CreationDraftStore
import org.junit.Assert.*
import org.junit.Test

class CreationDraftStoreTest {
    @Test fun separateSceneDraftsPreserveBackgroundJobsAndPickerResults() {
        val store=CreationDraftStore()
        val single=CommunityUiState(referencePostId=7,composeCreativePrompt="海边",composeJobId=12)
        store.remember(single)
        val pair=store.enter("cocreate",single)
        assertNull(pair.referencePostId)
        assertEquals(12,pair.composeJobId)
        val picked=pair.copy(referenceImageUri="content://private-scene",composeCreativePrompt="夜景")
        store.remember(picked)
        assertEquals(7,store.enter("compose",picked).referencePostId)
        val restored=store.enter("cocreate",single)
        assertEquals("content://private-scene",restored.referenceImageUri)
        assertEquals("夜景",restored.composeCreativePrompt)
        store.clear()
        assertNull(store.enter("compose",single).referencePostId)
    }
}
