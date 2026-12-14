package com.liveaicapture.mvp.ui

import java.net.URI

/** Prevent lookalike hosts, changed ports and external navigation receiving a session. */
internal fun trustedAgentPage(candidate: String, server: String): Boolean = runCatching {
    val expected = URI(server)
    val actual = URI(candidate)
    val effectivePort: (URI) -> Int = { if (it.port >= 0) it.port else if (it.scheme == "https") 443 else 80 }
    val secure = expected.scheme == "https" ||
        (expected.scheme == "http" && expected.host in setOf("127.0.0.1", "localhost", "10.0.2.2"))
    secure && actual.scheme == expected.scheme && actual.host != null &&
        actual.host.equals(expected.host, ignoreCase = true) &&
        effectivePort(actual) == effectivePort(expected) && actual.rawUserInfo == null &&
        actual.path in setOf(expected.path.trimEnd('/') + "/agent/ui",expected.path.trimEnd('/') + "/references/ui") && actual.rawQuery == null
}.getOrDefault(false)


internal data class AgentAction(val name: String, val jobId: Int? = null, val goal: String? = null,val referenceId:Int?=null,val versionId:Int?=null,val planIndex:Int?=null)

/** Accept only named actions from the configured Agent document, never arbitrary native calls. */
internal fun trustedAgentAction(candidate: String, currentPage: String, server: String): AgentAction? = runCatching {
    if (!trustedAgentPage(currentPage, server)) return null
    val uri = URI(candidate)
    if (uri.scheme != "cammate" || uri.rawUserInfo != null || uri.port != -1 ||
        uri.rawQuery != null || uri.rawFragment != null) return null
    when (uri.host) {
        "compose", "cocreate", "logout" -> if (uri.path in listOf("", "/")) AgentAction(uri.host) else null
        "shoot" -> uri.rawPath.removePrefix("/").takeIf { it.length in 1..1500 }
            ?.let { java.net.URLDecoder.decode(it,"UTF-8") }
            ?.takeIf { it.length in 1..160 && it.none { c -> c.isISOControl() } }
            ?.let { AgentAction("shoot",goal=it) }
        "refchat", "refcompose" -> uri.path.removePrefix("/").toIntOrNull()?.takeIf{it>0}?.let{AgentAction(uri.host,referenceId=it)}
        "refshoot" -> {
            val parts=uri.path.removePrefix("/").split("/")
            if(parts.size!=3)null else {
                val id=parts[0].toIntOrNull();val version=parts[1].toIntOrNull();val index=parts[2].toIntOrNull()
                if(id!=null&&id>0&&version!=null&&version>0&&index!=null&&index in 0..2)
                    AgentAction("refshoot",referenceId=id,versionId=version,planIndex=index) else null
            }
        }
        "save" -> uri.path.removePrefix("/").takeIf { it.matches(Regex("[0-9]{1,10}")) }
            ?.toIntOrNull()?.takeIf { it > 0 }?.let { AgentAction("save", it) }
        else -> null
    }
}.getOrNull()
