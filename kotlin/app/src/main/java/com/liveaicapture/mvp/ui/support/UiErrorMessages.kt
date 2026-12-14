package com.liveaicapture.mvp.ui.support



internal fun userFriendlyAuthError(throwable: Throwable?, action: String): String {
    val raw = throwable?.message.orEmpty().lowercase()
    return when {
        "email already registered" in raw -> "该邮箱已注册，请直接登录"
        "invalid email" in raw -> "邮箱格式不正确，请检查 @ 和域名后缀"
        "string_too_short" in raw && "\"password\"" in raw -> "密码至少 6 位"
        "string_too_long" in raw && "\"nickname\"" in raw -> "昵称最多 32 个字符"
        "invalid credentials" in raw -> "账号或密码错误"
        "timeout" in raw || "timed out" in raw -> "网络连接超时，请检查网络后重试"
        "failed to connect" in raw || "unable to resolve host" in raw -> "无法连接服务器，请检查网络或服务地址"
        action == "login" -> "登录失败，请检查账号或网络后重试"
        else -> "注册失败，请检查信息后重试"
    }
}

internal fun userFriendlyRetouchError(throwable: Throwable?): String {
    val raw = throwable?.message.orEmpty()
    val lowered = raw.lowercase()
    val reqId = extractRequestId(throwable)
    val suffix = reqId.takeIf { it.isNotBlank() }?.let { "（req=$it）" }.orEmpty()
    val base = when {
        "ark_image_api_key missing" in lowered -> "修图服务未配置 ARK_IMAGE_API_KEY"
        "http 401" in lowered || "http 403" in lowered -> "修图鉴权失败，请检查修图 API Key"
        "http 429" in lowered -> "修图服务限流，请稍后重试"
        "timed out" in lowered || "timeout" in lowered -> "修图超时，请稍后重试"
        "invalid image_base64" in lowered || "invalid image bytes" in lowered -> "图片格式异常，请重新拍照后重试"
        "http 5" in lowered -> "修图服务暂时不可用，请稍后重试"
        else -> "AI 修图失败，请检查网络和服务配置"
    }
    return base + suffix
}

internal fun extractRequestId(throwable: Throwable?): String {
    val text = throwable?.message.orEmpty()
    val match = Regex("""req=([A-Za-z0-9_\-]+)""").find(text) ?: return ""
    return match.groupValues.getOrNull(1).orEmpty()
}
