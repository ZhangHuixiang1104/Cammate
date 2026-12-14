package com.liveaicapture.mvp.ui.features

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.Job
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

internal class CreationFeature(private val env: CommunityEnvironment) {
    private val drafts=CreationDraftStore()
    fun enterDraft(mode:String){ env.community.update{drafts.enter(mode,it)} }
    fun rememberDraft(){drafts.remember(env.community.value)}
    private var composeJobPolling: Job? = null
    private var cocreateJobPolling: Job? = null
    fun reset() { drafts.clear(); composeJobPolling?.cancel(); cocreateJobPolling?.cancel(); composeJobPolling = null; cocreateJobPolling = null }
    private fun logClientError(scope: String, throwable: Throwable?, userHint: String) = env.error(scope, throwable, userHint)
    private fun logClientInfo(scope: String, message: String) = env.info(scope, message)

    fun updateCommunityPersonImageUri(uri: String?) {
        env.community.update { it.copy(personImageUri = uri, errorMessage = null,composeErrorCode="",cocreateErrorCode="") }
    }

    fun updateCommunityComposeStrength(value: Float) {
        env.community.update { it.copy(composeStrength = value.coerceIn(0f, 1f),composeErrorCode="",cocreateErrorCode="") }; rememberDraft()
    }

    fun clearComposedPreview() {
        composeJobPolling?.cancel()
        composeJobPolling = null
        env.community.update { it.copy(composeDialogVisible = false, composing = false) }
    }

    fun resumeCreativeJobs() {
        if (!env.auth.value.authenticated || env.token().isBlank()) return
        val state = env.community.value
        state.composeJobId?.takeIf {
            (state.composeJobStatus == "queued" || state.composeJobStatus == "running") && composeJobPolling?.isActive != true
        }?.let { jobId ->
            env.community.update {
                it.copy(composing = true, composeDialogVisible = true, composeErrorCode = "", composeErrorMessage = "", errorMessage = null)
            }
            launchComposeJobPolling(jobId)
        }
        state.cocreateJobId?.takeIf {
            (state.cocreateJobStatus == "queued" || state.cocreateJobStatus == "running") && cocreateJobPolling?.isActive != true
        }?.let { jobId ->
            env.community.update { it.copy(cocreating = true, cocreateErrorCode = "", cocreateErrorMessage = "", errorMessage = null) }
            launchCocreateJobPolling(jobId)
        }
    }

    fun forgetDeleted(ids:Set<Int>) {
        val state=env.community.value
        if(state.composeJobId in ids){composeJobPolling?.cancel();env.community.update{it.copy(composeJobId=null,composedPreviewBase64=null,composeDialogVisible=false,composing=false,composeJobStatus="")}}
        if(state.cocreateJobId in ids){cocreateJobPolling?.cancel();env.community.update{it.copy(cocreateJobId=null,cocreatePreviewBase64=null,cocreateCompareInputBase64=null,cocreating=false,cocreateJobStatus="")}}
    }

    fun updateCommunityReferenceImageUri(uri: String) {
        env.community.update { it.copy(referenceImageUri = uri, referencePostId = null,
            remakeGuide = null, remakeAnalysis = null, errorMessage = null,composeErrorCode="",cocreateErrorCode="") };rememberDraft()
    }

    fun updateComposeCreativePrompt(value: String) {
        env.community.update { it.copy(composeCreativePrompt = value.take(1000),composeErrorCode="",cocreateErrorCode="") };rememberDraft()
    }

    private suspend fun encodeCreationImages(uris: List<String>): List<String> =
        withContext(Dispatchers.IO) {
            uris.map { env.media.encodePhotoUriToBase64(it, maxSide = 1920, jpegQuality = 94) }
        }

    fun composeCommunityImage() {
        val state = env.community.value
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        if (state.composeJobId != null && (state.composeJobStatus == "queued" || state.composeJobStatus == "running")) {
            resumeCreativeJobs()
            return
        }
        val referenceId = state.referencePostId
        if (referenceId == null && state.referenceImageUri.isNullOrBlank()) {
            env.community.update { it.copy(errorMessage = "请先选择参考照片") }
            return
        }
        val personUri = state.personImageUri
        if (personUri.isNullOrBlank()) {
            env.community.update { it.copy(errorMessage = "请先选择半身或全身照") }
            return
        }
        if (state.composeJobStatus=="failed" && creativeInputMustChange(state.composeErrorCode)) {
            env.community.update{it.copy(errorMessage="请先调整图片或参数；结果待核查的任务不能原样重复提交")}
            return
        }
        if (state.composing) return

        env.scope.launch(env.job()) {
            val requestToken = env.token()
            env.community.update {
                it.copy(
                    composing = true,
                    composeDialogVisible = true,
                    composedPreviewBase64 = null,
                    composeCompareInputBase64 = null,
                    composeJobId = null,
                    composeJobStatus = "queued",
                    composeJobProgress = 0,
                    composeJobPriority = 100,
                    composeRetryCount = 0,
                    composeMaxRetries = 0,
                    composeNextRetryAt = null,
                    composeStartedAt = null,
                    composeHeartbeatAt = null,
                    composeLeaseExpiresAt = null,
                    composeCancelReason = "",
                    composeImplementationStatus = "ready",
                    composePlaceholderNotes = emptyList(),
                    composeErrorCode = "", composeErrorMessage = "",
                    composeRequestId = "",
                    errorMessage = null,
                )
            }
            try {
                val inputs = encodeCreationImages(listOfNotNull(personUri, state.referenceImageUri))
                val personBase64 = inputs[0]
                val sceneBase64 = inputs.getOrNull(1)
                val job = env.api.createComposeJob(
                    serverUrl = env.camera.value.settings.serverUrl,
                    bearerToken = requestToken,
                    referencePostId = referenceId,
                    personImageBase64 = personBase64,
                    strength = state.composeStrength,
                    referenceImageBase64 = sceneBase64,
                    creativePrompt = state.composeCreativePrompt,
                )
                env.community.update { current ->
                    current.copy(
                        composeJobId = job.jobId,
                        composeJobStatus = job.status,
                        composeJobProgress = job.progress.coerceIn(0, 100),
                        composeJobPriority = job.priority.coerceIn(1, 999),
                        composeRetryCount = job.retryCount.coerceAtLeast(0),
                        composeMaxRetries = job.maxRetries.coerceAtLeast(0),
                        composeNextRetryAt = job.nextRetryAt,
                        composeStartedAt = job.startedAt,
                        composeHeartbeatAt = job.heartbeatAt,
                        composeLeaseExpiresAt = job.leaseExpiresAt,
                        composeCancelReason = job.cancelReason,
                        composeRequestId = if (job.requestId.isBlank()) current.composeRequestId else job.requestId,
                    )
                }
                launchComposeJobPolling(job.jobId)
            } catch (e: Exception) {
                logClientError(
                    scope = "community.compose",
                    throwable = e,
                    userHint = "AI 融合失败",
                )
                env.community.update {
                    it.copy(
                        composing = false,
                        composeJobStatus = "failed",
                        composeErrorMessage = "AI 融合任务提交失败",
                        errorMessage = "AI 融合失败，请稍后重试",
                    )
                }
            }
        }
    }

    fun retryComposeJob() {
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        val jobId = env.community.value.composeJobId
        if (jobId == null || jobId <= 0) {
            env.community.update { it.copy(errorMessage = "当前没有可重试的融合任务") }
            return
        }
        env.scope.launch(env.job()) {
            val requestToken = env.token()
            env.community.update {
                it.copy(
                    composing = true,
                    composeJobStatus = "queued",
                    composeJobProgress = 0,
                    composeNextRetryAt = null,
                    composeStartedAt = null,
                    composeHeartbeatAt = null,
                    composeLeaseExpiresAt = null,
                    composeCancelReason = "",
                    composeErrorCode = "", composeErrorMessage = "",
                    errorMessage = null,
                )
            }
            try {
                val retried = env.api.retryCreativeJob(
                    serverUrl = env.camera.value.settings.serverUrl,
                    bearerToken = requestToken,
                    jobId = jobId,
                )
                env.community.update { current ->
                    current.copy(
                        composeJobStatus = retried.status,
                        composeJobProgress = retried.progress.coerceIn(0, 100),
                        composeJobPriority = retried.priority.coerceIn(1, 999),
                        composeRetryCount = retried.retryCount.coerceAtLeast(0),
                        composeMaxRetries = retried.maxRetries.coerceAtLeast(0),
                        composeNextRetryAt = retried.nextRetryAt,
                        composeStartedAt = retried.startedAt,
                        composeHeartbeatAt = retried.heartbeatAt,
                        composeLeaseExpiresAt = retried.leaseExpiresAt,
                        composeCancelReason = retried.cancelReason,
                        composeRequestId = if (retried.requestId.isBlank()) current.composeRequestId else retried.requestId,
                    )
                }
                launchComposeJobPolling(jobId)
            } catch (e: Exception) {
                logClientError(
                    scope = "community.compose.retry",
                    throwable = e,
                    userHint = "AI 融合重试失败",
                )
                env.community.update {
                    it.copy(
                        composing = false,
                        composeJobStatus = "failed",
                        composeErrorMessage = if (e.message.orEmpty().contains("request_image_expired")) {
                            "原图已过期，请重新选择人物照片"
                        } else "重试失败，请稍后再试",
                        errorMessage = null,
                    )
                }
            }
        }
    }

    fun cancelComposeJob() {
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        val jobId = env.community.value.composeJobId
        if (jobId == null || jobId <= 0) {
            env.community.update { it.copy(errorMessage = "当前没有可取消的融合任务") }
            return
        }
        env.scope.launch(env.job()) {
            val requestToken = env.token()
            try {
                val canceled = env.api.cancelCreativeJob(
                    serverUrl = env.camera.value.settings.serverUrl,
                    bearerToken = requestToken,
                    jobId = jobId,
                )
                composeJobPolling?.cancel()
                composeJobPolling = null
                env.community.update { current ->
                    current.copy(
                        composing = canceled.status == "queued" || canceled.status == "running",
                        composeJobStatus = canceled.status,
                        composeJobProgress = canceled.progress.coerceIn(0, 100),
                        composeJobPriority = canceled.priority.coerceIn(1, 999),
                        composeRetryCount = canceled.retryCount.coerceAtLeast(0),
                        composeMaxRetries = canceled.maxRetries.coerceAtLeast(0),
                        composeNextRetryAt = canceled.nextRetryAt,
                        composeStartedAt = canceled.startedAt,
                        composeHeartbeatAt = canceled.heartbeatAt,
                        composeLeaseExpiresAt = canceled.leaseExpiresAt,
                        composeCancelReason = canceled.cancelReason,
                        composeErrorMessage = if (canceled.status == "canceled") "任务已取消" else "正在取消任务",
                        errorMessage = null,
                    )
                }
                if (canceled.status == "queued" || canceled.status == "running") launchComposeJobPolling(jobId)
            } catch (e: Exception) {
                logClientError(
                    scope = "community.compose.cancel",
                    throwable = e,
                    userHint = "取消融合任务失败",
                )
                env.community.update {
                    it.copy(errorMessage = "取消融合任务失败，请稍后重试")
                }
            }
        }
    }

    fun saveComposedPreviewToGallery(onSaved: (String?) -> Unit = {}) {
        val preview = env.community.value.composedPreviewBase64
        if (preview.isNullOrBlank()) {
            onSaved(null)
            return
        }
        env.scope.launch(env.job()) {
            val uri = try {
                env.media.saveBase64ToGallery(preview, "CamMate_CommunityCompose")
            } catch (e: Exception) {
                logClientError(
                    scope = "community.compose.save",
                    throwable = e,
                    userHint = "融合结果保存失败",
                )
                null
            }
            onSaved(uri)
        }
    }

    fun updateCocreatePersonAUri(uri: String?) {
        env.community.update { it.copy(cocreatePersonAUri = uri, errorMessage = null,composeErrorCode="",cocreateErrorCode="") }
    }

    fun updateCocreatePersonBUri(uri: String?) {
        env.community.update { it.copy(cocreatePersonBUri = uri, errorMessage = null,composeErrorCode="",cocreateErrorCode="") }
    }

    fun clearCocreatePreview() {
        cocreateJobPolling?.cancel()
        cocreateJobPolling = null
        env.community.update { it.copy(cocreating = false) }
    }

    fun composeCocreateImage() {
        val state = env.community.value
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        if (state.cocreateJobId != null && (state.cocreateJobStatus == "queued" || state.cocreateJobStatus == "running")) {
            resumeCreativeJobs()
            return
        }
        val referenceId = state.referencePostId
        if (referenceId == null && state.referenceImageUri.isNullOrBlank()) {
            env.community.update { it.copy(errorMessage = "请先选择本地或社区场景图") }
            return
        }
        if (state.cocreateJobStatus=="failed" && creativeInputMustChange(state.cocreateErrorCode)) {
            env.community.update{it.copy(errorMessage="请先调整图片或参数；结果待核查的任务不能原样重复提交")}
            return
        }
        if (state.cocreating) return
        val personA = state.cocreatePersonAUri
        val personB = state.cocreatePersonBUri
        if (personA.isNullOrBlank() || personB.isNullOrBlank()) {
            env.community.update { it.copy(errorMessage = "请先选择两张人物照片") }
            return
        }

        env.scope.launch(env.job()) {
            val requestToken = env.token()
            env.community.update {
                it.copy(
                    cocreating = true,
                    cocreatePreviewBase64 = null,
                    cocreateCompareInputBase64 = null,
                    cocreateJobId = null,
                    cocreateJobStatus = "queued",
                    cocreateJobProgress = 0,
                    cocreateJobPriority = 100,
                    cocreateRetryCount = 0,
                    cocreateMaxRetries = 0,
                    cocreateNextRetryAt = null,
                    cocreateStartedAt = null,
                    cocreateHeartbeatAt = null,
                    cocreateLeaseExpiresAt = null,
                    cocreateCancelReason = "",
                    cocreateImplementationStatus = "ready",
                    cocreatePlaceholderNotes = emptyList(),
                    cocreateErrorCode = "", cocreateErrorMessage = "",
                    cocreateRequestId = "",
                    errorMessage = null,
                )
            }
            try {
                val inputs = encodeCreationImages(listOfNotNull(personA, personB, state.referenceImageUri))
                val personABase64 = inputs[0]
                val personBBase64 = inputs[1]
                val sceneBase64 = inputs.getOrNull(2)
                val job = env.api.createCocreateJob(
                    serverUrl = env.camera.value.settings.serverUrl,
                    bearerToken = requestToken,
                    referencePostId = referenceId,
                    personAImageBase64 = personABase64,
                    personBImageBase64 = personBBase64,
                    strength = state.composeStrength,
                    referenceImageBase64 = sceneBase64,
                    creativePrompt = state.composeCreativePrompt,
                )
                env.community.update { current ->
                    current.copy(
                        cocreateJobId = job.jobId,
                        cocreateJobStatus = job.status,
                        cocreateJobProgress = job.progress.coerceIn(0, 100),
                        cocreateJobPriority = job.priority.coerceIn(1, 999),
                        cocreateRetryCount = job.retryCount.coerceAtLeast(0),
                        cocreateMaxRetries = job.maxRetries.coerceAtLeast(0),
                        cocreateNextRetryAt = job.nextRetryAt,
                        cocreateStartedAt = job.startedAt,
                        cocreateHeartbeatAt = job.heartbeatAt,
                        cocreateLeaseExpiresAt = job.leaseExpiresAt,
                        cocreateCancelReason = job.cancelReason,
                        cocreateRequestId = if (job.requestId.isBlank()) current.cocreateRequestId else job.requestId,
                    )
                }
                launchCocreateJobPolling(job.jobId)
            } catch (e: Exception) {
                logClientError(
                    scope = "community.cocreate.compose",
                    throwable = e,
                    userHint = "双人共创失败",
                )
                env.community.update {
                    it.copy(
                        cocreating = false,
                        cocreateJobStatus = "failed",
                        cocreateErrorMessage = "双人共创任务提交失败",
                        errorMessage = "双人共创失败，请稍后重试",
                    )
                }
            }
        }
    }

    fun retryCocreateJob() {
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        val jobId = env.community.value.cocreateJobId
        if (jobId == null || jobId <= 0) {
            env.community.update { it.copy(errorMessage = "当前没有可重试的共创任务") }
            return
        }
        env.scope.launch(env.job()) {
            val requestToken = env.token()
            env.community.update {
                it.copy(
                    cocreating = true,
                    cocreateJobStatus = "queued",
                    cocreateJobProgress = 0,
                    cocreateNextRetryAt = null,
                    cocreateStartedAt = null,
                    cocreateHeartbeatAt = null,
                    cocreateLeaseExpiresAt = null,
                    cocreateCancelReason = "",
                    cocreateErrorCode = "", cocreateErrorMessage = "",
                    errorMessage = null,
                )
            }
            try {
                val retried = env.api.retryCreativeJob(
                    serverUrl = env.camera.value.settings.serverUrl,
                    bearerToken = requestToken,
                    jobId = jobId,
                )
                env.community.update { current ->
                    current.copy(
                        cocreateJobStatus = retried.status,
                        cocreateJobProgress = retried.progress.coerceIn(0, 100),
                        cocreateJobPriority = retried.priority.coerceIn(1, 999),
                        cocreateRetryCount = retried.retryCount.coerceAtLeast(0),
                        cocreateMaxRetries = retried.maxRetries.coerceAtLeast(0),
                        cocreateNextRetryAt = retried.nextRetryAt,
                        cocreateStartedAt = retried.startedAt,
                        cocreateHeartbeatAt = retried.heartbeatAt,
                        cocreateLeaseExpiresAt = retried.leaseExpiresAt,
                        cocreateCancelReason = retried.cancelReason,
                        cocreateRequestId = if (retried.requestId.isBlank()) current.cocreateRequestId else retried.requestId,
                    )
                }
                launchCocreateJobPolling(jobId)
            } catch (e: Exception) {
                logClientError(
                    scope = "community.cocreate.retry",
                    throwable = e,
                    userHint = "双人共创重试失败",
                )
                env.community.update {
                    it.copy(
                        cocreating = false,
                        cocreateJobStatus = "failed",
                        cocreateErrorMessage = if (e.message.orEmpty().contains("request_image_expired")) {
                            "原图已过期，请重新选择人物照片"
                        } else "重试失败，请稍后再试",
                        errorMessage = null,
                    )
                }
            }
        }
    }

    fun cancelCocreateJob() {
        if (!env.auth.value.authenticated || env.token().isBlank()) {
            env.community.update { it.copy(errorMessage = "请先登录") }
            return
        }
        val jobId = env.community.value.cocreateJobId
        if (jobId == null || jobId <= 0) {
            env.community.update { it.copy(errorMessage = "当前没有可取消的共创任务") }
            return
        }
        env.scope.launch(env.job()) {
            val requestToken = env.token()
            try {
                val canceled = env.api.cancelCreativeJob(
                    serverUrl = env.camera.value.settings.serverUrl,
                    bearerToken = requestToken,
                    jobId = jobId,
                )
                cocreateJobPolling?.cancel()
                cocreateJobPolling = null
                env.community.update { current ->
                    current.copy(
                        cocreating = canceled.status == "queued" || canceled.status == "running",
                        cocreateJobStatus = canceled.status,
                        cocreateJobProgress = canceled.progress.coerceIn(0, 100),
                        cocreateJobPriority = canceled.priority.coerceIn(1, 999),
                        cocreateRetryCount = canceled.retryCount.coerceAtLeast(0),
                        cocreateMaxRetries = canceled.maxRetries.coerceAtLeast(0),
                        cocreateNextRetryAt = canceled.nextRetryAt,
                        cocreateStartedAt = canceled.startedAt,
                        cocreateHeartbeatAt = canceled.heartbeatAt,
                        cocreateLeaseExpiresAt = canceled.leaseExpiresAt,
                        cocreateCancelReason = canceled.cancelReason,
                        cocreateErrorMessage = if (canceled.status == "canceled") "任务已取消" else "正在取消任务",
                        errorMessage = null,
                    )
                }
                if (canceled.status == "queued" || canceled.status == "running") launchCocreateJobPolling(jobId)
            } catch (e: Exception) {
                logClientError(
                    scope = "community.cocreate.cancel",
                    throwable = e,
                    userHint = "取消共创任务失败",
                )
                env.community.update {
                    it.copy(errorMessage = "取消共创任务失败，请稍后重试")
                }
            }
        }
    }

    private fun launchComposeJobPolling(jobId: Int) {
        composeJobPolling?.cancel()
        composeJobPolling = env.scope.launch(env.job()) {
            val requestToken = env.token()
            while (true) {
                val job = try {
                    env.api.getCreativeJob(
                        serverUrl = env.camera.value.settings.serverUrl,
                        bearerToken = requestToken,
                        jobId = jobId,
                    )
                } catch (ce: CancellationException) {
                    throw ce
                } catch (e: Exception) {
                    logClientError(
                        scope = "community.compose.job.poll",
                        throwable = e,
                        userHint = "AI 融合任务查询失败",
                    )
                    env.community.update {
                        it.copy(
                            composing = false,
                            composeErrorMessage = "任务查询失败，请继续查询",
                            errorMessage = "AI 融合任务状态获取失败，请稍后重试",
                        )
                    }
                    return@launch
                }

                val status = job.status.lowercase()
                env.community.update { state ->
                    state.copy(
                        composeJobId = job.jobId,
                        composeJobStatus = status,
                        composeErrorCode = job.errorCode,
                        composeJobProgress = job.progress.coerceIn(0, 100),
                        composeRetryCount = job.retryCount.coerceAtLeast(0),
                        composeMaxRetries = job.maxRetries.coerceAtLeast(0),
                        composeNextRetryAt = job.nextRetryAt,
                        composeJobPriority = job.priority.coerceIn(1, 999),
                        composeStartedAt = job.startedAt,
                        composeHeartbeatAt = job.heartbeatAt,
                        composeLeaseExpiresAt = job.leaseExpiresAt,
                        composeCancelReason = job.cancelReason,
                        composeImplementationStatus = job.implementationStatus,
                        composePlaceholderNotes = job.placeholderNotes,
                        composeErrorMessage = if (status == "failed" || status == "canceled") {
                            if (job.errorMessage.isBlank()) "AI 融合任务失败" else job.errorMessage
                        } else {
                            ""
                        },
                        composeRequestId = if (job.requestId.isBlank()) state.composeRequestId else job.requestId,
                    )
                }

                when (status) {
                    "queued", "running" -> delay(800)
                    "success" -> {
                        env.community.update { state ->
                            val image = job.composedImageBase64
                            if (image.isNullOrBlank()) {
                                state.copy(
                                    composing = false,
                                    composeJobStatus = "failed",
                                    composeErrorMessage = "任务完成但未返回图片",
                                    errorMessage = "AI 融合未返回有效图片，请重试",
                                )
                            } else {
                                state.copy(
                                    composing = false,
                                    composedPreviewBase64 = image,
                                    composeCompareInputBase64 = job.compareInputBase64,
                                    errorMessage = null,
                                )
                            }
                        }
                        return@launch
                    }
                    "failed" -> {
                        env.community.update {
                            it.copy(
                                composing = false,
                                errorMessage = if (job.errorMessage.isBlank()) "AI 融合任务失败，可重试" else job.errorMessage,
                            )
                        }
                        return@launch
                    }
                    "canceled" -> {
                        env.community.update {
                            it.copy(
                                composing = false,
                                errorMessage = "融合任务已取消",
                            )
                        }
                        return@launch
                    }
                    else -> delay(800)
                }
            }
        }
    }

    private fun launchCocreateJobPolling(jobId: Int) {
        cocreateJobPolling?.cancel()
        cocreateJobPolling = env.scope.launch(env.job()) {
            val requestToken = env.token()
            while (true) {
                val job = try {
                    env.api.getCreativeJob(
                        serverUrl = env.camera.value.settings.serverUrl,
                        bearerToken = requestToken,
                        jobId = jobId,
                    )
                } catch (ce: CancellationException) {
                    throw ce
                } catch (e: Exception) {
                    logClientError(
                        scope = "community.cocreate.job.poll",
                        throwable = e,
                        userHint = "双人共创任务查询失败",
                    )
                    env.community.update {
                        it.copy(
                            cocreating = false,
                            cocreateErrorMessage = "任务查询失败，请继续查询",
                            errorMessage = "双人共创任务状态获取失败，请稍后重试",
                        )
                    }
                    return@launch
                }

                val status = job.status.lowercase()
                env.community.update { state ->
                    state.copy(
                        cocreateJobId = job.jobId,
                        cocreateJobStatus = status,
                        cocreateErrorCode = job.errorCode,
                        cocreateJobProgress = job.progress.coerceIn(0, 100),
                        cocreateRetryCount = job.retryCount.coerceAtLeast(0),
                        cocreateMaxRetries = job.maxRetries.coerceAtLeast(0),
                        cocreateNextRetryAt = job.nextRetryAt,
                        cocreateJobPriority = job.priority.coerceIn(1, 999),
                        cocreateStartedAt = job.startedAt,
                        cocreateHeartbeatAt = job.heartbeatAt,
                        cocreateLeaseExpiresAt = job.leaseExpiresAt,
                        cocreateCancelReason = job.cancelReason,
                        cocreateImplementationStatus = job.implementationStatus,
                        cocreatePlaceholderNotes = job.placeholderNotes,
                        cocreateErrorMessage = if (status == "failed" || status == "canceled") {
                            if (job.errorMessage.isBlank()) "双人共创任务失败" else job.errorMessage
                        } else {
                            ""
                        },
                        cocreateRequestId = if (job.requestId.isBlank()) state.cocreateRequestId else job.requestId,
                    )
                }

                when (status) {
                    "queued", "running" -> delay(800)
                    "success" -> {
                        env.community.update { state ->
                            val image = job.composedImageBase64
                            if (image.isNullOrBlank()) {
                                state.copy(
                                    cocreating = false,
                                    cocreateJobStatus = "failed",
                                    cocreateErrorMessage = "任务完成但未返回图片",
                                    errorMessage = "双人共创未返回有效图片，请重试",
                                )
                            } else {
                                state.copy(
                                    cocreating = false,
                                    cocreatePreviewBase64 = image,
                                    cocreateCompareInputBase64 = job.compareInputBase64,
                                    errorMessage = null,
                                )
                            }
                        }
                        return@launch
                    }
                    "failed" -> {
                        env.community.update {
                            it.copy(
                                cocreating = false,
                                errorMessage = if (job.errorMessage.isBlank()) "双人共创任务失败，可重试" else job.errorMessage,
                            )
                        }
                        return@launch
                    }
                    "canceled" -> {
                        env.community.update {
                            it.copy(
                                cocreating = false,
                                errorMessage = "共创任务已取消",
                            )
                        }
                        return@launch
                    }
                    else -> delay(800)
                }
            }
        }
    }

    fun saveCocreatePreviewToGallery(onSaved: (String?) -> Unit = {}) {
        val preview = env.community.value.cocreatePreviewBase64
        if (preview.isNullOrBlank()) {
            onSaved(null)
            return
        }
        env.scope.launch(env.job()) {
            val uri = try {
                env.media.saveBase64ToGallery(preview, "CamMate_Cocreate")
            } catch (e: Exception) {
                logClientError(
                    scope = "community.cocreate.save",
                    throwable = e,
                    userHint = "双人共创结果保存失败",
                )
                null
            }
            onSaved(uri)
        }
    }

}
