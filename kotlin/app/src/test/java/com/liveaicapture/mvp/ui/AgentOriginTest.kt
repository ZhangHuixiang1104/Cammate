package com.liveaicapture.mvp.ui

import org.junit.Assert.*
import org.junit.Test

class AgentOriginTest {
    private val server = "https://49.232.157.127"
    @Test fun acceptsOnlyTheAgentPageAtTheConfiguredOrigin() {
        assertTrue(trustedAgentPage("$server/agent/ui", server))
        assertTrue(trustedAgentPage("$server:443/agent/ui", server))
        for (url in listOf("http://49.232.157.127/agent/ui", "$server:444/agent/ui",
            "https://49.232.157.127.evil.example/agent/ui", "https://49.232.157.127@evil.example/agent/ui",
            "$server/agent/ui?token=anything", "$server/auth/login", "file:///agent/ui")) {
            assertFalse(url, trustedAgentPage(url, server))
        }
    }
    @Test fun cleartextIsLimitedToLocalDevelopment() {
        assertTrue(trustedAgentPage("http://10.0.2.2:8010/agent/ui", "http://10.0.2.2:8010"))
        assertFalse(trustedAgentPage("http://49.232.157.127/agent/ui", "http://49.232.157.127"))
    }
    @Test fun referenceActionsRemainBoundToTheTrustedDocumentAndValidatedIds() {
        assertTrue(trustedAgentPage("$server/references/ui",server))
        val action=trustedAgentAction("cammate://refshoot/12/34/1","$server/references/ui",server)
        assertEquals(12,action?.referenceId);assertEquals(34,action?.versionId);assertEquals(1,action?.planIndex)
        for(path in listOf("refshoot/1/2/3","refshoot/1/-2/0","refshoot/1/2/0/extra","refchat/-1","refcompose/../1"))
            assertNull(path,trustedAgentAction("cammate://$path","$server/references/ui",server))
        assertNull(trustedAgentAction("cammate://refchat/12","https://evil.test/references/ui",server))
    }
    @Test fun cameraGoalOnlyComesFromTrustedPageAndHasBoundedText() {
        val action=trustedAgentAction("cammate://shoot/%E8%87%AA%E7%84%B6%E4%BA%BA%E5%83%8F",server+"/agent/ui",server)
        assertEquals("自然人像",action?.goal)
        assertNull(trustedAgentAction("cammate://shoot/goal","https://evil.test/agent/ui",server))
        assertNull(trustedAgentAction("cammate://shoot/"+ "x".repeat(161),server+"/agent/ui",server))
        assertNull(trustedAgentAction("cammate://shoot/%0A",server+"/agent/ui",server))
    }

}
