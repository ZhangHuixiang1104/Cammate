package com.liveaicapture.mvp.network

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import com.liveaicapture.mvp.data.AnalyzeEvent
import com.liveaicapture.mvp.data.CaptureMode
import com.liveaicapture.mvp.data.SceneType
import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlin.coroutines.coroutineContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody

class AnalyzeApiClient(
    private val httpClient: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(4, TimeUnit.SECONDS)
        .readTimeout(16, TimeUnit.SECONDS)
        .writeTimeout(16, TimeUnit.SECONDS)
        .callTimeout(18, TimeUnit.SECONDS)
        .build(),
) {
    private val json = Json { ignoreUnknownKeys = true }
    private val requestMediaType = "application/json; charset=utf-8".toMediaType()

    suspend fun analyze(
        serverUrl: String,
        bearerToken: String,
        imageBase64: String,
        rotationDegrees: Int,
        lensFacing: String,
        exposureCompensation: Int,
        captureMode: String,
        sceneHint: String,
        previousTipText: String,
        recentTipTexts: List<String> = emptyList(),
        subjectCenter: Offset? = null,
        subjectBbox: Rect? = null,
        shootingGoal: String = "",
        previousObservation: String = "",
        guidanceState: String = "",
        guidanceIntent: String = "balanced",
        frameStable: Boolean,
        stabilityScore: Float,
        onRawLine: (String) -> Unit,
        onEvent: (AnalyzeEvent) -> Unit,
    ) {
        return withContext(Dispatchers.IO) {
            val requestId = newRequestId("analyze")
            val payload = buildJsonObject {
                put("image_base64", JsonPrimitive(imageBase64))
                put(
                    "client_context",
                    buildJsonObject {
                        put("rotation_degrees", JsonPrimitive(rotationDegrees))
                        put("lens_facing", JsonPrimitive(lensFacing))
                        put("exposure_compensation", JsonPrimitive(exposureCompensation))
                        put("capture_mode", JsonPrimitive(captureMode))
                        put("scene_hint", JsonPrimitive(sceneHint))
                        put("previous_tip_text", JsonPrimitive(previousTipText.take(80)))
                        put(
                            "recent_tip_texts",
                            buildJsonArray {
                                recentTipTexts.takeLast(4).forEach { tip ->
                                    add(JsonPrimitive(tip.take(80)))
                                }
                            },
                        )
                        subjectCenter?.let { center ->
                            put(
                                "subject_center_norm",
                                buildJsonArray {
                                    add(JsonPrimitive(center.x.coerceIn(0f, 1f)))
                                    add(JsonPrimitive(center.y.coerceIn(0f, 1f)))
                                },
                            )
                        }
                        subjectBbox?.let { box ->
                            put(
                                "subject_bbox_norm",
                                buildJsonArray {
                                    add(JsonPrimitive(box.left.coerceIn(0f, 1f)))
                                    add(JsonPrimitive(box.top.coerceIn(0f, 1f)))
                                    add(JsonPrimitive(box.right.coerceIn(0f, 1f)))
                                    add(JsonPrimitive(box.bottom.coerceIn(0f, 1f)))
                                },
                            )
                        }
                        put("shooting_goal", JsonPrimitive(shootingGoal.take(160)))
                        put("previous_observation", JsonPrimitive(previousObservation.take(120)))
                        put("guidance_state", JsonPrimitive(guidanceState.takeIf { it in setOf("adjust","hold","ready","uncertain") } ?: ""))
                        put("guidance_intent",JsonPrimitive(if(guidanceIntent=="refine") "refine" else "balanced"))
                        put("frame_stable", JsonPrimitive(frameStable))
                        put("stability_score", JsonPrimitive(stabilityScore.coerceIn(0f, 1f)))
                    },
                )
            }.toString()

            val request = Request.Builder()
                .url("${serverUrl.trimEnd('/')}/analyze")
                .header("Authorization", "Bearer $bearerToken")
                .header("x-request-id", requestId)
                .post(payload.toRequestBody(requestMediaType))
                .build()

            val call = httpClient.newCall(request)
            coroutineContext[Job]?.invokeOnCompletion { call.cancel() }

            call.execute().use { response ->
                val responseRequestId = response.header("x-request-id").orEmpty().ifBlank { requestId }
                if (!response.isSuccessful) {
                    val raw = response.body?.string().orEmpty()
                    throw IOException(parseHttpError(json, raw, response.code, responseRequestId))
                }
                val body = response.body ?: throw IOException("Empty response body")
                val source = body.source()
                while (true) {
                    val line = source.readUtf8Line() ?: break
                    coroutineContext.ensureActive()
                    val trimmed = line.trim()
                    if (trimmed.isEmpty()) {
                        continue
                    }
                    onRawLine(trimmed)
                    parseLineAsEvents(trimmed).forEach(onEvent)
                }
            }
        }
    }

    private fun parseLineAsEvents(line: String): List<AnalyzeEvent> {
        return try {
            val element = json.parseToJsonElement(line)
            when (element) {
                is JsonObject -> parseObject(element)
                is JsonArray -> element.flatMap { item ->
                    if (item is JsonObject) parseObject(item) else emptyList()
                }
                else -> emptyList()
            }
        } catch (_: Exception) {
            emptyList()
        }
    }

    private fun parseObject(obj: JsonObject): List<AnalyzeEvent> {
        val type = obj["type"]?.jsonPrimitive?.content
        if (type != null) {
            val event = parseTypedEvent(type, obj)
            return if (event == null) emptyList() else listOf(event)
        }

        val events = mutableListOf<AnalyzeEvent>()
        obj["scene"]?.jsonObject?.let {
            parseTypedEvent(
                "scene",
                buildJsonObject {
                    put("type", JsonPrimitive("scene"))
                    it.forEach { (k, v) -> put(k, v) }
                },
            )?.let(events::add)
        }
        obj["strategy"]?.jsonObject?.let {
            parseTypedEvent(
                "strategy",
                buildJsonObject {
                    put("type", JsonPrimitive("strategy"))
                    it.forEach { (k, v) -> put(k, v) }
                },
            )?.let(events::add)
        }
        obj["target"]?.jsonObject?.let {
            parseTypedEvent(
                "target",
                buildJsonObject {
                    put("type", JsonPrimitive("target"))
                    it.forEach { (k, v) -> put(k, v) }
                },
            )?.let(events::add)
        }
        obj["ui"]?.jsonObject?.let {
            parseTypedEvent(
                "ui",
                buildJsonObject {
                    put("type", JsonPrimitive("ui"))
                    it.forEach { (k, v) -> put(k, v) }
                },
            )?.let(events::add)
        }
        obj["param"]?.jsonObject?.let {
            parseTypedEvent(
                "param",
                buildJsonObject {
                    put("type", JsonPrimitive("param"))
                    it.forEach { (k, v) -> put(k, v) }
                },
            )?.let(events::add)
        }
        if (events.isNotEmpty() && events.none { it is AnalyzeEvent.Done }) {
            events += AnalyzeEvent.Done
        }
        return events
    }

    private fun parseTypedEvent(type: String, obj: JsonObject): AnalyzeEvent? {
        return when (type) {
            "scene" -> {
                val scene = SceneType.fromRaw(obj["scene"]?.jsonPrimitive?.content ?: "general")
                val mode = CaptureMode.fromRaw(obj["mode"]?.jsonPrimitive?.content ?: "auto")
                val confidence = (obj["confidence"]?.jsonPrimitive?.doubleOrNull ?: 0.5).toFloat()
                AnalyzeEvent.Scene(scene = scene, mode = mode, confidence = confidence)
            }

            "strategy" -> {
                val point = parseNormPoint(obj["target_point_norm"])
                val rawGrid = obj["grid"]?.jsonPrimitive?.content?.trim()?.lowercase()
                val grid = when (rawGrid) {
                    "thirds", "center", "none" -> rawGrid
                    else -> "none"
                }
                AnalyzeEvent.Strategy(
                    grid = grid,
                    targetPoint = point,
                )
            }

            "guidance" -> AnalyzeEvent.Guidance(
                state = obj["state"]?.jsonPrimitive?.content ?: "uncertain",
                observation = obj["observation"]?.jsonPrimitive?.content.orEmpty(),
                actionType = obj["action_type"]?.jsonPrimitive?.content ?: "none",
                needsVisualRecheck = obj["needs_visual_recheck"]?.jsonPrimitive?.booleanOrNull ?: true,
                focus = obj["focus"]?.jsonPrimitive?.content ?: "overall",
                issueKey = obj["issue_key"]?.jsonPrimitive?.content.orEmpty(),
                optionalInstruction = obj["optional_instruction"]?.jsonPrimitive?.content.orEmpty(),
                checks = (obj["checks"] as? JsonObject)?.mapNotNull { (key,value) ->
                    (value as? JsonPrimitive)?.content?.let { key to it }
                }?.toMap().orEmpty(),
            )

            "target" -> {
                val bbox = parseNormRect(obj["bbox_norm"])
                val center = parseNormPoint(obj["center_norm"])
                AnalyzeEvent.Target(bbox = bbox, center = center)
            }

            "ui" -> AnalyzeEvent.Ui(
                text = obj["text"]?.jsonPrimitive?.content ?: "请调整构图",
                level = obj["level"]?.jsonPrimitive?.content ?: "info",
            )

            "error" -> AnalyzeEvent.Error(
                text = obj["text"]?.jsonPrimitive?.content ?: "云端分析失败，请重试",
            )

            "param" -> AnalyzeEvent.Param(
                exposureCompensation = obj["exposure_compensation"]?.jsonPrimitive?.intOrNull ?: 0,
            )

            "done" -> AnalyzeEvent.Done
            else -> null
        }
    }

    private fun parseNormPoint(element: JsonElement?): Offset? {
        val arr = element as? JsonArray ?: return null
        if (arr.size < 2) return null
        val x = arr[0].jsonPrimitive.doubleOrNull ?: return null
        val y = arr[1].jsonPrimitive.doubleOrNull ?: return null
        return Offset(x.toFloat().coerceIn(0f, 1f), y.toFloat().coerceIn(0f, 1f))
    }

    private fun parseNormRect(element: JsonElement?): Rect? {
        val arr = element as? JsonArray ?: return null
        if (arr.size < 4) return null
        val x1 = arr[0].jsonPrimitive.doubleOrNull ?: return null
        val y1 = arr[1].jsonPrimitive.doubleOrNull ?: return null
        val x2 = arr[2].jsonPrimitive.doubleOrNull ?: return null
        val y2 = arr[3].jsonPrimitive.doubleOrNull ?: return null
        val left = minOf(x1, x2).toFloat().coerceIn(0f, 1f)
        val top = minOf(y1, y2).toFloat().coerceIn(0f, 1f)
        val right = maxOf(x1, x2).toFloat().coerceIn(0f, 1f)
        val bottom = maxOf(y1, y2).toFloat().coerceIn(0f, 1f)
        return Rect(left, top, right, bottom)
    }
}
