package com.liveaicapture.mvp

import com.liveaicapture.mvp.ui.components.photoAspect
import org.junit.Assert.assertEquals
import org.junit.Test

class PhotoAspectTest {
    @Test fun actualRatiosAndBoundedLongImages() {
        assertEquals(.75f,photoAspect(300,400),.001f)
        assertEquals(1.5f,photoAspect(600,400),.001f)
        assertEquals(.55f,photoAspect(100,3000),.001f)
        assertEquals(1.9f,photoAspect(3000,100),.001f)
        assertEquals(1f,photoAspect(null,null),.001f)
        assertEquals(1f,photoAspect(0,40),.001f)
    }
}
