package com.liveaicapture.mvp.ui.features.creation

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.*
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.MediaType.Companion.toMediaType
import java.io.IOException
import java.util.concurrent.TimeUnit

data class CreationRecord(val id: Int, val title: String, val status: String,
    val createdAt: Long, val thumbnail: String?, val error: String = "",val errorCode:String="",val resultKind:String="image",val mediaStatus:String="available")
data class CreationPage(val items: List<CreationRecord>, val cursor: Int?)
data class CreationDetail(val id: Int, val title: String, val status: String,
    val error: String, val errorCode: String, val resultUrl: String?, val referenceUrl: String?,
    val canRetry: Boolean, val canCancel: Boolean, val placeholder: Boolean,
    val previewUrl:String?=null,val resultKind:String="image",val mediaStatus:String="available",val textResult:List<String> = emptyList())

/** 记录、详情和图片分别加载，列表不携带 Base64。 */
class CreationHistoryRepository {
    private val http = OkHttpClient.Builder().connectTimeout(6,TimeUnit.SECONDS)
        .callTimeout(20,TimeUnit.SECONDS).build()
    private val json = Json { ignoreUnknownKeys=true }
    private fun JsonObject.str(key: String) = this[key]?.jsonPrimitive?.contentOrNull.orEmpty()
    private fun JsonObject.optional(key: String) = str(key).takeIf { it.isNotBlank() }

    private suspend fun request(server: String, token: String, path: String, post: Boolean=false): JsonObject =
        withContext(Dispatchers.IO) {
            val builder=Request.Builder().url(server.trimEnd('/')+path).header("Authorization","Bearer "+token)
            if(post) builder.post("{}".toRequestBody("application/json".toMediaType()))
            val call=http.newCall(builder.build())
            val hook=currentCoroutineContext()[Job]?.invokeOnCompletion { call.cancel() }
            try {
                call.execute().use { response ->
                    val body=response.body?.string().orEmpty()
                    if(!response.isSuccessful) throw IOException(when(response.code) {
                        401 -> "登录已失效，请重新登录"
                        404 -> "这条创作记录已不可用"
                        409 -> "任务状态已变化，请刷新后查看"
                        else -> "暂时无法连接，请稍后重试"
                    })
                    json.parseToJsonElement(body).jsonObject
                }
            } finally { hook?.dispose() }
        }

    suspend fun page(server: String,token: String,cursor: Int?,filter:String="all"): CreationPage {
        val data=request(server,token,"/community/creative/jobs?limit=20&status=$filter"+(cursor?.let{"&before="+it}?:""))
        return CreationPage(data["items"]!!.jsonArray.map { value ->
            val row=value.jsonObject
            CreationRecord(row["job_id"]!!.jsonPrimitive.int,row.str("title"),row.str("status"),
                row["created_at"]!!.jsonPrimitive.long,row.optional("thumbnail_url"),row.str("error_message"),row.str("error_code"),row.str("result_kind").ifBlank{"image"},row.str("media_status").ifBlank{"available"})
        },data["next_cursor"]?.jsonPrimitive?.intOrNull)
    }
    suspend fun detail(server: String,token: String,id: Int): CreationDetail {
        val row=request(server,token,"/agent/creations/"+id)
        return CreationDetail(id,row.str("title"),row.str("status"),row.str("error_message"),row.str("error_code"),
            row.optional("result_url"),row.optional("reference_url"),
            row["can_retry"]?.jsonPrimitive?.booleanOrNull==true,
            row["can_cancel"]?.jsonPrimitive?.booleanOrNull==true,row.str("implementation_status")=="placeholder",row.optional("preview_url"),row.str("result_kind").ifBlank{"image"},
            row.str("media_status").ifBlank{"available"},(row["text_result"] as? JsonArray)?.mapNotNull{(it as? JsonPrimitive)?.contentOrNull}.orEmpty())
    }
    suspend fun delete(server:String,token:String,ids:Set<Int>) = withContext(Dispatchers.IO) {
        require(ids.isNotEmpty()&&ids.size<=100)
        val payload=buildJsonObject{put("job_ids",JsonArray(ids.map{JsonPrimitive(it)}))}
        val req=Request.Builder().url(server.trimEnd('/')+"/agent/creations/delete")
            .header("Authorization","Bearer $token").post(payload.toString().toRequestBody("application/json".toMediaType())).build()
        http.newCall(req).execute().use{if(!it.isSuccessful)throw IOException("删除未成功，请刷新后重试")}
    }

    suspend fun act(server: String,token: String,id: Int,action: String) {
        require(action in setOf("cancel","retry"))
        request(server,token,"/agent/jobs/"+id+"/"+action,true)
    }
}
